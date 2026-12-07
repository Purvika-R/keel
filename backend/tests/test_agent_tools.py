from contextlib import contextmanager
from decimal import Decimal
import json
from types import SimpleNamespace
import uuid

from langchain_core.messages import AIMessage, ToolMessage
import pytest
from pydantic import ValidationError

from app.agents import graph, tools
from app.models.audit import AgentTrace
from app.models.invoice import Invoice


class FakeResults:
    def __init__(self, rows):
        self.rows = rows

    def all(self):
        return self.rows


class FakeVendorSession:
    def __init__(self, vendor=None):
        self.vendor = vendor
        self.scalar_calls = 0
        self.invoice_query_params = None

    def get(self, _model, _key):
        return None

    def scalar(self, _statement):
        self.scalar_calls += 1
        # Vendor codes are checked first, then the vendor name.
        return self.vendor if self.scalar_calls == 2 else None

    def scalars(self, statement):
        self.invoice_query_params = statement.compile().params
        return FakeResults([])


def _vendor():
    return SimpleNamespace(
        id=uuid.uuid4(),
        vendor_code="VND-042",
        name="Stark Industries Ltd.",
        status="ACTIVE",
        risk_tier="LOW",
        w9_verified=True,
        payment_terms_days=30,
        bank_account_last4="4321",
    )


def _install_vendor_session(monkeypatch, db):
    @contextmanager
    def session():
        yield db

    monkeypatch.setattr(tools, "db_session", session)


def test_lookup_vendor_history_resolves_legacy_vendor_code_argument_to_master_id(monkeypatch):
    vendor = _vendor()
    db = FakeVendorSession(vendor)
    _install_vendor_session(monkeypatch, db)

    result = json.loads(tools.lookup_vendor_history.invoke({"vendor_code": vendor.name}))

    assert result["found"] is True
    assert result["vendor_id"] == str(vendor.id)
    assert result["vendor_code"] == "VND-042"
    assert result["name"] == vendor.name
    assert db.invoice_query_params["vendor_id_1"] == vendor.id


def test_lookup_vendor_history_returns_unknown_without_fabricating_vendor(monkeypatch):
    db = FakeVendorSession()
    _install_vendor_session(monkeypatch, db)

    result = json.loads(tools.lookup_vendor_history.invoke({"vendor_reference": "No Such Supplier"}))

    assert result["found"] is False
    assert "not found" in result["error"]


def test_lookup_vendor_history_requires_vendor_reference():
    with pytest.raises(ValidationError):
        tools.lookup_vendor_history.invoke({})

    lookup_schema = tools.lookup_vendor_history.args_schema.model_json_schema()
    assert lookup_schema["required"] == ["vendor_reference"]


def test_vendor_tools_use_consistent_reference_schema():
    similar_schema = tools.check_similar_invoices.args_schema.model_json_schema()

    assert set(similar_schema["required"]) == {"vendor_reference", "amount"}
    # Older model output is accepted while the published schema uses one canonical field.
    parsed = tools.lookup_vendor_history.args_schema.model_validate({"vendor_code": "Stark Industries Ltd."})
    assert parsed.vendor_reference == "Stark Industries Ltd."
    assert set(tools.lookup_purchase_order_details.args_schema.model_json_schema()["required"]) == {"po_number"}
    assert set(tools.search_ap_policies.args_schema.model_json_schema()["required"]) == {"query"}
    assert set(tools.inspect_ocr_evidence.args_schema.model_json_schema()["required"]) == {"invoice_id", "keyword"}


def test_tool_runtime_error_is_returned_to_model_and_recorded_in_trace(monkeypatch):
    invoice = SimpleNamespace(
        id=uuid.uuid4(),
        invoice_number="INV-TEST-1",
        vendor_id=None,
        extracted_vendor_name="Stark Industries Ltd.",
        extracted_po_number=None,
        total_amount=Decimal("125.00"),
        ai_investigation_memo={},
    )

    class GraphSession:
        traces = []

        def get(self, model, _key):
            return invoice if model is Invoice else None

        def add(self, row):
            self.traces.append(row)

    graph_db = GraphSession()

    @contextmanager
    def graph_session():
        yield graph_db

    @contextmanager
    def failed_tool_session():
        raise RuntimeError("database connection details must not leak")
        yield

    monkeypatch.setattr(graph, "db_session", graph_session)
    monkeypatch.setattr(graph, "resolve_provider_config", lambda _settings: None)
    monkeypatch.setattr(tools, "db_session", failed_tool_session)
    monkeypatch.setattr(graph, "INVESTIGATION_TOOLS", [tools.lookup_vendor_history])

    class FakeChat:
        calls = 0
        messages_seen = []

        def bind_tools(self, _registered_tools):
            return self

        def invoke(self, messages):
            self.messages_seen.append(messages)
            self.calls += 1
            if self.calls == 1:
                return AIMessage(
                    content="",
                    tool_calls=[{
                        "name": "lookup_vendor_history",
                        "args": {"vendor_code": "Stark Industries Ltd."},
                        "id": "call-vendor-history",
                    }],
                )
            return AIMessage(content=json.dumps({
                "executive_summary": "Vendor history lookup failed; manual review is needed.",
                "key_findings": ["Vendor master lookup was unavailable."],
                "cited_policies": [],
                "recommended_action": "RECOMMEND_HOLD",
                "confidence": 0.4,
            }))

    chat = FakeChat()
    monkeypatch.setattr(graph, "get_chat_model", lambda *_args, **_kwargs: chat)

    graph.investigate_exceptions_node({
        "invoice_id": str(invoice.id),
        "run_id": "test-run",
        "step_order": 4,
        "exception_codes": ["VENDOR_REVIEW"],
    })

    trace = next(row for row in graph_db.traces if isinstance(row, AgentTrace))
    assert trace.status == "DEGRADED"
    assert trace.tool_calls[0]["status"] == "ERROR"
    assert trace.tool_calls[0]["error_type"] == "RuntimeError"
    error_result = json.loads(trace.tool_calls[0]["result_preview"])
    assert error_result == {"error": "Investigation tool failed", "error_type": "RuntimeError"}
    assert "database connection details" not in trace.tool_calls[0]["result_preview"]
    tool_messages = [message for message in chat.messages_seen[1] if isinstance(message, ToolMessage)]
    assert len(tool_messages) == 1
    assert json.loads(tool_messages[0].content)["error"] == "Investigation tool failed"
    assert invoice.ai_investigation_memo["recommended_action"] == "RECOMMEND_HOLD"
