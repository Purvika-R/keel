from datetime import date, datetime, timezone
from decimal import Decimal, InvalidOperation
import json
import re
import time
from typing import Any
import uuid

from langchain_core.messages import HumanMessage, SystemMessage, ToolMessage
from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel, Field, ValidationError

from app.agents.state import APWorkflowState
from app.agents.tools import INVESTIGATION_TOOLS
from app.core.llm_factory import get_chat_model, invoke_with_transient_retries, resolve_provider_config
from app.core.permissions import evaluate_deterministic_routing
from app.database import db_session
from app.models.audit import AgentTrace
from app.models.invoice import ApprovalDecision, Invoice, InvoiceLineItem
from app.models.policy import APSettings
from app.services.audit_service import log_audit_event
from app.services.duplicate_detector import detect_duplicates
from app.services.extraction_service import extract_invoice_structured, normalize_invoice_number
from app.services.financial_validator import validate_invoice_financials
from app.services.ocr_service import extract_text_from_document
from app.services.po_matcher import match_purchase_order
from app.services.rag_service import embed_text_safe, search_policies_rag
from app.services.vendor_verifier import match_and_verify_vendor


class InvestigationMemoSchema(BaseModel):
    executive_summary: str = Field(description="Concise 2-3 sentence summary of findings")
    key_findings: list[str] = Field(default_factory=list)
    cited_policies: list[str] = Field(default_factory=list)
    recommended_action: str = Field(
        description="One of: RECOMMEND_APPROVE, RECOMMEND_HOLD, RECOMMEND_REJECT, REQUEST_VENDOR_INFO"
    )
    confidence: float = Field(default=0.8)


INVESTIGATION_SYSTEM_PROMPT = """You are the Lead Accounts Payable Investigation Agent at Keel AP.
Your job is to investigate invoice exceptions, variances, duplicates, vendor anomalies, and policy compliance.

You have access to live investigation tools:
- lookup_vendor_history
- lookup_purchase_order_details
- search_ap_policies
- check_similar_invoices
- inspect_ocr_evidence

INSTRUCTIONS:
1. Call the relevant tools to gather concrete evidence (vendor history, PO/GRN details, split-invoice checks, AP policies, or OCR evidence) before concluding.
   For lookup_vendor_history and check_similar_invoices, pass the vendor master name or code as vendor_reference. The tools resolve that reference against the vendor master; do not use the name as an internal vendor ID.
2. NEVER invent figures, PO numbers, or policy rules. Cite only facts returned by tools or context.
3. Note that final approval/blocking authority is enforced deterministically by policy rules—your memo provides decision support for human reviewers.
4. Once you have gathered enough evidence, respond with valid JSON matching:
{
  "executive_summary": "...",
  "key_findings": ["..."],
  "cited_policies": ["POL-001", "..."],
  "recommended_action": "RECOMMEND_APPROVE | RECOMMEND_HOLD | RECOMMEND_REJECT | REQUEST_VENDOR_INFO",
  "confidence": 0.0-1.0
}"""


def _to_dec(val: Any) -> Decimal | None:
    if val is None or val == "":
        return None
    try:
        return Decimal(str(val)).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError):
        return None


def _to_dec4(val: Any) -> Decimal | None:
    if val is None or val == "":
        return None
    try:
        return Decimal(str(val)).quantize(Decimal("0.0001"))
    except (InvalidOperation, ValueError):
        return None


def _to_date(val: Any) -> date | None:
    if not val:
        return None
    try:
        return date.fromisoformat(str(val).strip()[:10])
    except ValueError:
        return None


def _record_trace(
    db,
    invoice_id: uuid.UUID,
    run_id: str,
    step_order: int,
    node_name: str,
    status: str,
    summary: str,
    started_at: float,
    tool_calls: list[dict] | None = None,
    rag_citations: list[dict] | None = None,
    output_snapshot: dict | None = None,
) -> int:
    duration_ms = int((time.perf_counter() - started_at) * 1000)
    db.add(
        AgentTrace(
            invoice_id=invoice_id,
            run_id=run_id,
            step_order=step_order,
            node_name=node_name,
            status=status,
            summary=summary,
            tool_calls=tool_calls or [],
            rag_citations=rag_citations or [],
            output_snapshot=output_snapshot or {},
            duration_ms=duration_ms,
        )
    )
    return step_order + 1


def ocr_and_extract_node(state: APWorkflowState) -> dict[str, Any]:
    t0 = time.perf_counter()
    inv_id = uuid.UUID(state["invoice_id"])
    step = state.get("step_order", 1)

    with db_session() as db:
        inv = db.get(Invoice, inv_id)
        if not inv:
            return {"fatal_error": "Invoice not found"}

        settings_row = db.get(APSettings, 1)
        provider_cfg = resolve_provider_config(settings_row)
        existing_overrides = dict((inv.extracted_payload or {}).get("_manual_overrides") or {})

        ocr_res = extract_text_from_document(inv.file_path, inv.mime_type)
        inv.ocr_text = ocr_res.text
        inv.ocr_engine = ocr_res.engine
        inv.ocr_confidence = ocr_res.confidence

        llm_retry_events: list[dict[str, Any]] = []
        def record_extraction_retry(attempt: int, exc: Exception) -> None:
            llm_retry_events.append({"attempt": attempt, "error_type": type(exc).__name__})

        try:
            ext_res = extract_invoice_structured(ocr_res.text, provider_cfg, on_retry=record_extraction_retry)
        except Exception as exc:
            ext_res = {
                "payload": {},
                "grounding_warnings": [f"LLM extraction error: {exc}"],
                "extraction_confidence": 0.0,
                "error": str(exc),
            }

        payload = dict(ext_res.get("payload") or {})
        if existing_overrides.get("invoice_number"):
            payload["invoice_number"] = existing_overrides["invoice_number"]
        if existing_overrides.get("po_number"):
            payload["po_number"] = existing_overrides["po_number"]
        if existing_overrides:
            payload["_manual_overrides"] = existing_overrides

        inv.extracted_payload = payload
        inv.extraction_confidence = ext_res.get("extraction_confidence", 0.0)
        inv.extracted_vendor_name = payload.get("vendor_name")
        inv.extracted_po_number = payload.get("po_number")
        inv.invoice_number = payload.get("invoice_number")
        inv.normalized_invoice_number = normalize_invoice_number(payload.get("invoice_number"))
        inv.invoice_date = _to_date(payload.get("invoice_date"))
        inv.due_date = _to_date(payload.get("due_date"))
        inv.currency = (payload.get("currency") or "USD").upper()[:8]
        inv.subtotal = _to_dec(payload.get("subtotal"))
        inv.tax_amount = _to_dec(payload.get("tax_amount"))
        inv.shipping_amount = _to_dec(payload.get("shipping_amount"))
        inv.discount_amount = _to_dec(payload.get("discount_amount"))
        inv.total_amount = _to_dec(payload.get("total_amount"))

        # Replace line items cleanly on re-run
        db.query(InvoiceLineItem).filter(InvoiceLineItem.invoice_id == inv.id).delete()
        for idx, item in enumerate(payload.get("line_items") or [], start=1):
            db.add(
                InvoiceLineItem(
                    invoice_id=inv.id,
                    line_number=item.get("line_number") or idx,
                    sku=item.get("sku"),
                    description=item.get("description") or f"Line Item {idx}",
                    quantity=_to_dec4(item.get("quantity")),
                    unit_price=_to_dec4(item.get("unit_price")),
                    line_total=_to_dec(item.get("line_total")),
                )
            )

        # Compute content embedding for semantic duplicate checks
        embed_input = f"Vendor: {inv.extracted_vendor_name}\nInvoice: {inv.invoice_number}\nTotal: {inv.total_amount}\n{ocr_res.text[:2500]}"
        inv.content_embedding = embed_text_safe(embed_input, provider_cfg)

        next_step = _record_trace(
            db=db,
            invoice_id=inv_id,
            run_id=state["run_id"],
            step_order=step,
            node_name="ocr_and_extract",
            status="COMPLETED" if not ext_res.get("error") else "WARNING",
            summary=(
                f"Extracted via {ocr_res.engine} (OCR conf {ocr_res.confidence:.0%}, "
                f"extraction conf {inv.extraction_confidence:.0%}). "
                f"Invoice #{inv.invoice_number or 'N/A'}, Total ${inv.total_amount or 'N/A'}."
            ),
            started_at=t0,
            output_snapshot={
                "ocr_engine": ocr_res.engine,
                "ocr_confidence": ocr_res.confidence,
                "extraction_confidence": inv.extraction_confidence,
                "grounding_warnings": ext_res.get("grounding_warnings", []),
                "llm_retry_events": llm_retry_events,
            },
        )

    return {
        "step_order": next_step,
        "ocr_text": ocr_res.text,
        "ocr_engine": ocr_res.engine,
        "ocr_confidence": ocr_res.confidence,
        "extracted_payload": payload,
        "extraction_confidence": ext_res.get("extraction_confidence", 0.0),
        "grounding_warnings": ext_res.get("grounding_warnings", []),
        "exception_codes": [],
        "fatal_error": ext_res.get("error") if ext_res.get("error") == "INSUFFICIENT_OCR_TEXT" else None,
    }


def vendor_verify_node(state: APWorkflowState) -> dict[str, Any]:
    t0 = time.perf_counter()
    inv_id = uuid.UUID(state["invoice_id"])
    payload = state.get("extracted_payload") or {}
    exceptions = list(state.get("exception_codes") or [])

    with db_session() as db:
        inv = db.get(Invoice, inv_id)
        settings_row = db.get(APSettings, 1)
        provider_cfg = resolve_provider_config(settings_row)
        overrides = payload.get("_manual_overrides") or {}
        override_vid = uuid.UUID(overrides["vendor_id"]) if overrides.get("vendor_id") else None

        res = match_and_verify_vendor(
            db=db,
            extracted_vendor_name=payload.get("vendor_name"),
            extracted_tax_id=payload.get("vendor_tax_id"),
            extracted_email=payload.get("vendor_email"),
            extracted_bank_last4=payload.get("bank_account_last4"),
            provider_cfg=provider_cfg,
            override_vendor_id=override_vid,
        )
        inv.vendor_id = uuid.UUID(res["vendor_id"]) if res.get("vendor_id") else None
        inv.vendor_verification = res
        for code in res.get("exception_codes", []):
            if code not in exceptions:
                exceptions.append(code)

        next_step = _record_trace(
            db=db,
            invoice_id=inv_id,
            run_id=state["run_id"],
            step_order=state["step_order"],
            node_name="vendor_verify",
            status="COMPLETED" if not res.get("exception_codes") else "FLAGGED",
            summary=(
                f"Matched vendor {res.get('vendor_name')} ({res.get('vendor_code')}) via {res.get('match_method')}"
                if res.get("matched")
                else "Failed to match extracted vendor against verified supplier master."
            ),
            started_at=t0,
            output_snapshot=res,
        )

    return {
        "step_order": next_step,
        "vendor_verification": res,
        "vendor_id": res.get("vendor_id"),
        "exception_codes": exceptions,
    }


def duplicate_detect_node(state: APWorkflowState) -> dict[str, Any]:
    t0 = time.perf_counter()
    inv_id = uuid.UUID(state["invoice_id"])
    exceptions = list(state.get("exception_codes") or [])

    with db_session() as db:
        inv = db.get(Invoice, inv_id)
        settings_row = db.get(APSettings, 1)
        near_days = settings_row.near_dup_days_window if settings_row else 7

        dup_res = detect_duplicates(
            db=db,
            current_invoice_id=inv.id,
            file_sha256=inv.file_sha256,
            vendor_id=inv.vendor_id,
            normalized_invoice_number=inv.normalized_invoice_number,
            invoice_date=inv.invoice_date,
            total_amount=inv.total_amount,
            content_embedding=inv.content_embedding,
            near_dup_days_window=near_days,
        )
        inv.duplicate_check = dup_res
        for code in dup_res.get("exception_codes", []):
            if code not in exceptions:
                exceptions.append(code)

        next_step = _record_trace(
            db=db,
            invoice_id=inv_id,
            run_id=state["run_id"],
            step_order=state["step_order"],
            node_name="duplicate_detect",
            status="FLAGGED" if dup_res.get("findings") else "COMPLETED",
            summary=(
                f"Detected {len(dup_res['findings'])} duplicate/near-duplicate signal(s)."
                if dup_res.get("findings")
                else "Passed SHA-256, exact key, amount/date, and pgvector duplicate checks."
            ),
            started_at=t0,
            output_snapshot=dup_res,
        )

    return {
        "step_order": next_step,
        "duplicate_check": dup_res,
        "exception_codes": exceptions,
    }


def po_match_and_validate_node(state: APWorkflowState) -> dict[str, Any]:
    t0 = time.perf_counter()
    inv_id = uuid.UUID(state["invoice_id"])
    payload = state.get("extracted_payload") or {}
    exceptions = list(state.get("exception_codes") or [])

    with db_session() as db:
        inv = db.get(Invoice, inv_id)
        settings_row = db.get(APSettings, 1)
        pct_tol = settings_row.price_variance_pct_tolerance if settings_row else Decimal("2.00")
        abs_tol = settings_row.amount_variance_abs_tolerance if settings_row else Decimal("25.00")

        val_res = validate_invoice_financials(
            invoice_number=inv.invoice_number,
            invoice_date=inv.invoice_date,
            due_date=inv.due_date,
            subtotal=inv.subtotal,
            tax_amount=inv.tax_amount,
            shipping_amount=inv.shipping_amount,
            discount_amount=inv.discount_amount,
            total_amount=inv.total_amount,
            line_items=payload.get("line_items") or [],
        )
        match_res = match_purchase_order(
            db=db,
            current_invoice_id=inv.id,
            vendor_id=inv.vendor_id,
            extracted_po_number=inv.extracted_po_number,
            invoice_lines=payload.get("line_items") or [],
            invoice_total=inv.total_amount,
            price_pct_tol=pct_tol,
            amount_abs_tol=abs_tol,
        )

        inv.validation_results = val_res
        inv.match_results = match_res
        inv.matched_po_id = uuid.UUID(match_res["po_id"]) if match_res.get("po_id") else None

        # Update line-item match metadata
        match_by_ln = {m["line_number"]: m for m in match_res.get("line_matches", [])}
        for line_obj in inv.line_items:
            m = match_by_ln.get(line_obj.line_number)
            if m:
                line_obj.matched_po_line_id = uuid.UUID(m["matched_po_line_id"]) if m.get("matched_po_line_id") else None
                line_obj.gl_code = m.get("gl_code") or (inv.vendor.default_gl_code if inv.vendor else None)
                line_obj.variance_amount = _to_dec(m.get("variance_amount"))
                line_obj.variance_pct = m.get("variance_pct")
                line_obj.match_status = m.get("match_status", "UNMATCHED")

        for code in val_res.get("exception_codes", []) + match_res.get("exception_codes", []):
            if code not in exceptions:
                exceptions.append(code)

        next_step = _record_trace(
            db=db,
            invoice_id=inv_id,
            run_id=state["run_id"],
            step_order=state["step_order"],
            node_name="po_match_and_validate",
            status="COMPLETED" if not (val_res["exception_codes"] or match_res["exception_codes"]) else "FLAGGED",
            summary=f"Math valid={val_res['math_valid']}. {match_res['summary']}",
            started_at=t0,
            output_snapshot={"validation": val_res, "match": match_res},
        )

    return {
        "step_order": next_step,
        "validation_results": val_res,
        "match_results": match_res,
        "exception_codes": exceptions,
    }


def rag_policy_retrieve_node(state: APWorkflowState) -> dict[str, Any]:
    t0 = time.perf_counter()
    inv_id = uuid.UUID(state["invoice_id"])
    exceptions = state.get("exception_codes") or []
    match_status = (state.get("match_results") or {}).get("match_status", "")

    with db_session() as db:
        inv = db.get(Invoice, inv_id)
        settings_row = db.get(APSettings, 1)
        provider_cfg = resolve_provider_config(settings_row)

        query = (
            f"Accounts payable invoice approval policy for vendor {inv.extracted_vendor_name or 'unknown'}, "
            f"amount {inv.total_amount}, PO status {match_status}, exceptions: {', '.join(exceptions) or 'clean invoice'}"
        )
        citations = search_policies_rag(db, query, provider_cfg, top_k=4)

        next_step = _record_trace(
            db=db,
            invoice_id=inv_id,
            run_id=state["run_id"],
            step_order=state["step_order"],
            node_name="rag_policy_retrieve",
            status="COMPLETED",
            summary=f"Retrieved {len(citations)} relevant AP policy chunks via pgvector RAG.",
            started_at=t0,
            rag_citations=citations,
        )

    return {
        "step_order": next_step,
        "rag_policies": citations,
    }


def _should_investigate(state: APWorkflowState) -> str:
    if state.get("fatal_error") == "INSUFFICIENT_OCR_TEXT":
        return "route"
    exceptions = state.get("exception_codes") or []
    if exceptions:
        return "investigate"
    with db_session() as db:
        inv = db.get(Invoice, uuid.UUID(state["invoice_id"]))
        settings_row = db.get(APSettings, 1)
        auto_limit = settings_row.auto_approve_limit if settings_row else Decimal("1000.00")
        if inv and inv.total_amount and inv.total_amount > auto_limit:
            return "investigate"
    return "route"


def _parse_investigation_json(text: str, citations: list[dict]) -> dict[str, Any]:
    cleaned = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL).strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    start, end = cleaned.find("{"), cleaned.rfind("}")
    if start != -1 and end > start:
        try:
            obj = json.loads(cleaned[start : end + 1])
            memo = InvestigationMemoSchema.model_validate(obj)
            return memo.model_dump()
        except Exception:
            pass
    return {
        "executive_summary": cleaned[:600] if cleaned else "Investigation completed; review tool evidence.",
        "key_findings": [],
        "cited_policies": [c.get("policy_code", "") for c in citations if c.get("policy_code")],
        "recommended_action": "RECOMMEND_HOLD",
        "confidence": 0.7,
    }


def investigate_exceptions_node(state: APWorkflowState) -> dict[str, Any]:
    t0 = time.perf_counter()
    inv_id = uuid.UUID(state["invoice_id"])
    tool_trace_log: list[dict[str, Any]] = []
    agent_degraded = False
    citations = state.get("rag_policies") or []

    with db_session() as db:
        inv = db.get(Invoice, inv_id)
        settings_row = db.get(APSettings, 1)
        provider_cfg = resolve_provider_config(settings_row)

        case_brief = {
            "invoice_id": str(inv.id),
            "invoice_number": inv.invoice_number,
            "vendor_id": str(inv.vendor_id) if inv.vendor_id else None,
            "vendor_name": inv.extracted_vendor_name,
            "po_number": inv.extracted_po_number,
            "total_amount": str(inv.total_amount) if inv.total_amount is not None else None,
            "exception_codes": state.get("exception_codes") or [],
            "vendor_checks": (state.get("vendor_verification") or {}).get("checks", []),
            "duplicate_findings": (state.get("duplicate_check") or {}).get("findings", []),
            "validation_errors": (state.get("validation_results") or {}).get("errors", []),
            "match_summary": (state.get("match_results") or {}).get("summary"),
            "rag_policy_snippets": [
                {
                    "policy_code": c.get("policy_code"),
                    "title": c.get("title"),
                    "excerpt": (c.get("chunk_text") or "")[:260],
                }
                for c in citations
            ],
        }

        messages = [
            SystemMessage(content=INVESTIGATION_SYSTEM_PROMPT),
            HumanMessage(
                content=(
                    "Investigate this AP invoice case and call 1-2 relevant tools before producing your final JSON memo:\n"
                    f"{json.dumps(case_brief, indent=2, default=str)}"
                )
            ),
        ]

        tool_map = {t.name: t for t in INVESTIGATION_TOOLS}
        memo: dict[str, Any] = {}

        def record_investigation_retry(attempt: int, exc: Exception) -> None:
            tool_trace_log.append({
                "type": "llm_retry",
                "operation": "investigation",
                "attempt": attempt,
                "error_type": type(exc).__name__,
            })

        try:
            chat = get_chat_model(provider_cfg, temperature=0.0).bind_tools(INVESTIGATION_TOOLS)
            for _round in range(2):
                ai_msg = invoke_with_transient_retries(
                    lambda: chat.invoke(messages),
                    operation="exception investigation",
                    on_retry=record_investigation_retry,
                )
                messages.append(ai_msg)
                tool_calls = getattr(ai_msg, "tool_calls", None) or []
                if not tool_calls:
                    content = ai_msg.content if isinstance(ai_msg.content, str) else str(ai_msg.content)
                    memo = _parse_investigation_json(content, citations)
                    break

                for tc in tool_calls:
                    t_name = tc.get("name", "")
                    t_args = tc.get("args") or {}
                    t_id = tc.get("id") or str(uuid.uuid4())
                    tool_fn = tool_map.get(t_name)
                    trace_entry = {"tool": t_name, "args": t_args}
                    if tool_fn is None:
                        agent_degraded = True
                        result_str = json.dumps({"error": "Unknown investigation tool", "error_type": "UnknownTool"})
                        trace_entry.update({"status": "ERROR", "error_type": "UnknownTool"})
                    else:
                        try:
                            result_str = tool_fn.invoke(t_args)
                            trace_entry["status"] = "COMPLETED"
                        except Exception as exc:
                            agent_degraded = True
                            error_result: dict[str, Any] = {
                                "error": "Investigation tool failed",
                                "error_type": type(exc).__name__,
                            }
                            if isinstance(exc, ValidationError):
                                error_result["validation_errors"] = [
                                    {"loc": [str(part) for part in item["loc"]], "message": item["msg"]}
                                    for item in exc.errors(include_input=False)
                                ]
                            result_str = json.dumps(error_result)
                            trace_entry.update({"status": "ERROR", "error_type": type(exc).__name__})
                    trace_entry["result_preview"] = result_str[:600]
                    tool_trace_log.append(trace_entry)
                    messages.append(ToolMessage(content=result_str, tool_call_id=t_id))
            else:
                # Final synthesis turn if tool rounds maxed out
                final_chat = get_chat_model(provider_cfg, temperature=0.0, json_mode=True)
                final_messages = messages + [HumanMessage(content="Summarize your findings now as the final JSON memo.")]
                final_msg = invoke_with_transient_retries(
                    lambda: final_chat.invoke(final_messages),
                    operation="investigation final synthesis",
                    on_retry=record_investigation_retry,
                )
                content = final_msg.content if isinstance(final_msg.content, str) else str(final_msg.content)
                memo = _parse_investigation_json(content, citations)
        except Exception as exc:
            agent_degraded = True
            memo = {
                "executive_summary": f"Automated investigation agent could not complete LLM tool loop ({exc}). Deterministic validation & RAG policy hits remain active.",
                "key_findings": [f"Active exceptions: {', '.join(state.get('exception_codes') or ['High value review'])}"],
                "cited_policies": [c.get("policy_code", "") for c in citations if c.get("policy_code")],
                "recommended_action": "RECOMMEND_HOLD",
                "confidence": 0.5,
            }

        memo["tools_invoked"] = [t["tool"] for t in tool_trace_log if t.get("tool")]
        inv.ai_investigation_memo = memo

        next_step = _record_trace(
            db=db,
            invoice_id=inv_id,
            run_id=state["run_id"],
            step_order=state["step_order"],
            node_name="investigate_exceptions",
            status="DEGRADED" if agent_degraded else "COMPLETED",
            summary=memo.get("executive_summary", "Investigation completed."),
            started_at=t0,
            tool_calls=tool_trace_log,
            rag_citations=citations,
            output_snapshot=memo,
        )

    return {
        "step_order": next_step,
        "investigation_memo": memo,
    }


def deterministic_route_node(state: APWorkflowState) -> dict[str, Any]:
    t0 = time.perf_counter()
    inv_id = uuid.UUID(state["invoice_id"])
    exceptions = list(state.get("exception_codes") or [])
    match_status = (state.get("match_results") or {}).get("match_status", "UNMATCHED_NO_PO")

    with db_session() as db:
        inv = db.get(Invoice, inv_id)
        settings_row = db.get(APSettings, 1)

        auto_limit = settings_row.auto_approve_limit if settings_row else Decimal("1000.00")
        mgr_limit = settings_row.manager_approve_limit if settings_row else Decimal("10000.00")
        min_ocr = settings_row.min_ocr_confidence if settings_row else Decimal("0.65")

        if state.get("fatal_error") == "INSUFFICIENT_OCR_TEXT":
            from app.core.permissions import RoutingDecision

            if "INSUFFICIENT_OCR_TEXT" not in exceptions:
                exceptions.append("INSUFFICIENT_OCR_TEXT")
            decision = RoutingDecision(
                status="EXTRACTION_FAILED",
                requires_human_review=True,
                assigned_approver_role="AP_CLERK",
                risk_score=90,
                rules_triggered=[{
                    "rule_id": "RULE-000",
                    "severity": "HIGH",
                    "message": "Document text could not be reliably extracted by PyMuPDF or Tesseract OCR.",
                }],
                rationale="Document unreadable / insufficient OCR text; routed to EXTRACTION_FAILED.",
            )
        else:
            decision = evaluate_deterministic_routing(
                total_amount=inv.total_amount,
                exception_codes=exceptions,
                ocr_confidence=inv.ocr_confidence,
                extraction_confidence=inv.extraction_confidence,
                po_match_status=match_status,
                auto_approve_limit=auto_limit,
                manager_approve_limit=mgr_limit,
                min_ocr_confidence=min_ocr,
            )

        prev_status = inv.status
        inv.status = decision.status
        inv.requires_human_review = decision.requires_human_review
        inv.assigned_approver_role = decision.assigned_approver_role
        inv.risk_score = decision.risk_score
        inv.exception_codes = list(dict.fromkeys(exceptions))

        if decision.status == "AUTO_APPROVED":
            inv.approved_at = datetime.now(timezone.utc)
            db.add(
                ApprovalDecision(
                    invoice_id=inv.id,
                    decision="AUTO_APPROVED",
                    decided_by_user_id=None,
                    decided_by_label="Keel Deterministic Policy Engine",
                    is_automated=True,
                    rules_triggered=decision.rules_triggered,
                    rationale=decision.rationale,
                )
            )

        routing_dict = {
            "status": decision.status,
            "requires_human_review": decision.requires_human_review,
            "assigned_approver_role": decision.assigned_approver_role,
            "risk_score": decision.risk_score,
            "rules_triggered": decision.rules_triggered,
            "rationale": decision.rationale,
        }

        next_step = _record_trace(
            db=db,
            invoice_id=inv_id,
            run_id=state["run_id"],
            step_order=state["step_order"],
            node_name="deterministic_route",
            status="COMPLETED",
            summary=f"Status -> {decision.status} (Risk {decision.risk_score}/100). {decision.rationale}",
            started_at=t0,
            output_snapshot=routing_dict,
        )

        log_audit_event(
            db=db,
            actor_type="AGENT",
            actor_id="langgraph_ap_orchestrator",
            action="AP_WORKFLOW_COMPLETED",
            entity_type="INVOICE",
            entity_id=str(inv.id),
            before_state={"status": prev_status},
            after_state={
                "status": inv.status,
                "risk_score": inv.risk_score,
                "exception_codes": inv.exception_codes,
                "assigned_approver_role": inv.assigned_approver_role,
            },
            reason=decision.rationale,
            trace_id=state["run_id"],
        )

    return {
        "step_order": next_step,
        "routing_decision": routing_dict,
    }


def build_ap_workflow():
    """Compile the LangGraph AP Department StateGraph."""
    graph = StateGraph(APWorkflowState)
    graph.add_node("ocr_and_extract", ocr_and_extract_node)
    graph.add_node("vendor_verify", vendor_verify_node)
    graph.add_node("duplicate_detect", duplicate_detect_node)
    graph.add_node("po_match_and_validate", po_match_and_validate_node)
    graph.add_node("rag_policy_retrieve", rag_policy_retrieve_node)
    graph.add_node("investigate_exceptions", investigate_exceptions_node)
    graph.add_node("deterministic_route", deterministic_route_node)

    graph.add_edge(START, "ocr_and_extract")
    graph.add_edge("ocr_and_extract", "vendor_verify")
    graph.add_edge("vendor_verify", "duplicate_detect")
    graph.add_edge("duplicate_detect", "po_match_and_validate")
    graph.add_edge("po_match_and_validate", "rag_policy_retrieve")
    graph.add_conditional_edges(
        "rag_policy_retrieve",
        _should_investigate,
        {
            "investigate": "investigate_exceptions",
            "route": "deterministic_route",
        },
    )
    graph.add_edge("investigate_exceptions", "deterministic_route")
    graph.add_edge("deterministic_route", END)
    return graph.compile()


AP_WORKFLOW_APP = build_ap_workflow()


def run_ap_workflow_for_invoice(invoice_id: uuid.UUID, run_id: str | None = None) -> dict[str, Any]:
    """Execute the full LangGraph AP department pipeline for a given invoice."""
    run_id = run_id or f"run-{str(uuid.uuid4())[:8]}"
    with db_session() as db:
        inv = db.get(Invoice, invoice_id)
        if not inv:
            raise ValueError(f"Invoice {invoice_id} not found")
        inv.status = "PROCESSING"

    result = AP_WORKFLOW_APP.invoke({
        "invoice_id": str(invoice_id),
        "run_id": run_id,
        "step_order": 1,
    })
    return result
