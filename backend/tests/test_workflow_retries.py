from pathlib import Path
import sys
import uuid

import httpx

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.api import invoices as invoice_api


def test_transient_workflow_failure_retries_then_succeeds(monkeypatch):
    calls = []
    failure_events = []

    def run(invoice_id, run_id):
        calls.append(run_id)
        if len(calls) == 1:
            raise httpx.ConnectError("Ollama temporarily unreachable")
        return {"status": "AUTO_APPROVED"}

    monkeypatch.setattr(invoice_api, "run_ap_workflow_for_invoice", run)
    monkeypatch.setattr(invoice_api, "_record_workflow_failure", lambda *args: failure_events.append(args[-1]))
    monkeypatch.setattr(invoice_api.time, "sleep", lambda _delay: None)

    assert invoice_api._execute_workflow_with_retries(uuid.uuid4()) is True
    assert len(calls) == 2
    assert failure_events == [True]


def test_retry_exhaustion_records_final_failure_without_extra_attempt(monkeypatch):
    calls = []
    failure_events = []

    def run(invoice_id, run_id):
        calls.append(run_id)
        raise httpx.ConnectError("Ollama unavailable")

    monkeypatch.setattr(invoice_api, "run_ap_workflow_for_invoice", run)
    monkeypatch.setattr(invoice_api, "_record_workflow_failure", lambda *args: failure_events.append(args[-1]))
    monkeypatch.setattr(invoice_api.time, "sleep", lambda _delay: None)

    assert invoice_api._execute_workflow_with_retries(uuid.uuid4()) is False
    assert len(calls) == invoice_api.WORKFLOW_MAX_ATTEMPTS
    assert failure_events == [True, True, False]


def test_permanent_workflow_failure_is_not_retried(monkeypatch):
    calls = []
    failure_events = []

    def run(invoice_id, run_id):
        calls.append(run_id)
        raise ValueError("invalid workflow input")

    monkeypatch.setattr(invoice_api, "run_ap_workflow_for_invoice", run)
    monkeypatch.setattr(invoice_api, "_record_workflow_failure", lambda *args: failure_events.append(args[-1]))

    assert invoice_api._execute_workflow_with_retries(uuid.uuid4()) is False
    assert len(calls) == 1
    assert failure_events == [False]
