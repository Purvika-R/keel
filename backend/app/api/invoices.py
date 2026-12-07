import hashlib
import logging
from pathlib import Path
import time
import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, Query, UploadFile
from fastapi.responses import FileResponse
import httpx
from sqlalchemy import desc, func, or_, select
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session, selectinload

from app.agents.graph import run_ap_workflow_for_invoice
from app.api.deps import get_current_user
from app.config import get_settings
from app.database import get_db
from app.models.audit import AgentTrace
from app.models.invoice import Invoice
from app.models.user import User
from app.schemas.common import InvoiceDetailOut, InvoicePatchRequest, InvoiceSummaryOut
from app.services.audit_service import log_audit_event


logger = logging.getLogger(__name__)
WORKFLOW_MAX_ATTEMPTS = 3
WORKFLOW_RETRY_DELAYS = (1.0, 3.0)
RETRYABLE_WORKFLOW_ERRORS = (httpx.TransportError, OperationalError, TimeoutError, ConnectionError)


router = APIRouter(prefix="/api/invoices", tags=["invoices"])

ALLOWED_EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg", ".webp", ".tiff", ".tif"}


def _record_workflow_failure(
    invoice_id: uuid.UUID,
    run_id: str,
    attempt: int,
    exc: Exception,
    will_retry: bool,
) -> None:
    from app.database import db_session

    with db_session() as db:
        inv = db.get(Invoice, invoice_id)
        if not inv:
            return
        step_order = (db.scalar(
            select(func.max(AgentTrace.step_order)).where(AgentTrace.run_id == run_id)
        ) or 0) + 1
        error_text = str(exc)[:1000]
        db.add(AgentTrace(
            invoice_id=invoice_id,
            run_id=run_id,
            step_order=step_order,
            node_name="workflow_execution",
            status="RETRYING" if will_retry else "FAILED",
            summary=f"Workflow attempt {attempt}/{WORKFLOW_MAX_ATTEMPTS} failed: {error_text}",
            tool_calls=[],
            rag_citations=[],
            output_snapshot={
                "attempt": attempt,
                "max_attempts": WORKFLOW_MAX_ATTEMPTS,
                "error_type": type(exc).__name__,
                "retryable": isinstance(exc, RETRYABLE_WORKFLOW_ERRORS),
            },
            duration_ms=0,
        ))
        log_audit_event(
            db=db,
            actor_type="AGENT",
            actor_id="langgraph_ap_orchestrator",
            action="AP_WORKFLOW_ATTEMPT_FAILED" if will_retry else "AP_WORKFLOW_FAILED",
            entity_type="INVOICE",
            entity_id=str(invoice_id),
            after_state={"attempt": attempt, "status": "RETRYING" if will_retry else "EXTRACTION_FAILED"},
            reason=error_text,
            trace_id=run_id,
        )
        if not will_retry:
            inv.status = "EXTRACTION_FAILED"
            inv.exception_codes = list(dict.fromkeys([*(inv.exception_codes or []), "WORKFLOW_ERROR"]))
            result = dict(inv.validation_results or {})
            result["workflow_error"] = {
                "type": type(exc).__name__,
                "message": error_text,
                "attempts": attempt,
            }
            inv.validation_results = result


def _execute_workflow_with_retries(invoice_id: uuid.UUID) -> bool:
    for attempt in range(1, WORKFLOW_MAX_ATTEMPTS + 1):
        run_id = f"{invoice_id}:attempt-{attempt}"
        try:
            run_ap_workflow_for_invoice(invoice_id, run_id=run_id)
            return True
        except Exception as exc:
            retryable = isinstance(exc, RETRYABLE_WORKFLOW_ERRORS)
            will_retry = retryable and attempt < WORKFLOW_MAX_ATTEMPTS
            try:
                _record_workflow_failure(invoice_id, run_id, attempt, exc, will_retry)
            except Exception:
                # Database outages may also prevent persisting a failure trace; retain
                # the original exception and keep bounded retries alive.
                logger.exception("Could not persist workflow failure trace for invoice %s", invoice_id)
            if not will_retry:
                logger.exception("AP workflow failed for invoice %s after %s attempt(s)", invoice_id, attempt)
                return False
            logger.warning(
                "Transient AP workflow failure for invoice %s on attempt %s/%s: %s",
                invoice_id,
                attempt,
                WORKFLOW_MAX_ATTEMPTS,
                exc,
            )
            time.sleep(WORKFLOW_RETRY_DELAYS[attempt - 1])
    return False


def _bg_run_workflow(invoice_id: uuid.UUID) -> None:
    _execute_workflow_with_retries(invoice_id)


def _persist_and_dispatch_invoice(
    db: Session,
    background_tasks: BackgroundTasks,
    raw_bytes: bytes,
    file_name: str,
    mime_type: str,
    current_user: User,
    sync: bool,
    source: str = "upload",
) -> Invoice:
    sha256 = hashlib.sha256(raw_bytes).hexdigest()
    settings = get_settings()
    inv_id = uuid.uuid4()
    safe_name = f"{inv_id}_{Path(file_name).name}"
    dest = Path(settings.upload_dir) / safe_name
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(raw_bytes)

    inv = Invoice(
        id=inv_id,
        file_name=file_name,
        file_path=str(dest),
        file_sha256=sha256,
        mime_type=mime_type,
        status="PROCESSING",
        uploaded_by_id=current_user.id,
    )
    db.add(inv)
    log_audit_event(
        db=db,
        actor_type="USER",
        actor_id=current_user.email,
        action="INVOICE_UPLOADED",
        entity_type="INVOICE",
        entity_id=str(inv_id),
        after_state={"file_name": inv.file_name, "sha256": sha256, "source": source},
    )
    db.commit()

    if sync:
        _execute_workflow_with_retries(inv_id)
    else:
        background_tasks.add_task(_bg_run_workflow, inv_id)

    return db.scalar(
        select(Invoice)
        .options(
            selectinload(Invoice.line_items),
            selectinload(Invoice.approval_decisions),
            selectinload(Invoice.agent_traces),
        )
        .where(Invoice.id == inv_id)
    )


@router.post("/upload", response_model=InvoiceDetailOut)
async def upload_invoice(
    background_tasks: BackgroundTasks,
    file: UploadFile = File(...),
    sync: bool = Query(default=False, description="Run LangGraph pipeline synchronously before returning"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ext = Path(file.filename or "").suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file format '{ext}'. Allowed: {', '.join(sorted(ALLOWED_EXTENSIONS))}",
        )

    max_bytes = get_settings().max_upload_bytes
    raw_bytes = await file.read(max_bytes + 1)
    if len(raw_bytes) > max_bytes:
        raise HTTPException(status_code=413, detail=f"Invoice file exceeds the {max_bytes}-byte upload limit.")
    if not raw_bytes:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")

    return _persist_and_dispatch_invoice(
        db=db,
        background_tasks=background_tasks,
        raw_bytes=raw_bytes,
        file_name=file.filename or f"invoice{ext}",
        mime_type=file.content_type or "application/octet-stream",
        current_user=current_user,
        sync=sync,
        source="upload",
    )


@router.get("", response_model=list[InvoiceSummaryOut])
def list_invoices(
    status: str | None = None,
    search: str | None = None,
    vendor_id: uuid.UUID | None = None,
    limit: int = Query(default=100, le=500),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = select(Invoice).order_by(desc(Invoice.created_at)).limit(limit)
    if status:
        q = q.where(Invoice.status == status)
    if vendor_id:
        q = q.where(Invoice.vendor_id == vendor_id)
    if search:
        pattern = f"%{search.strip()}%"
        q = q.where(
            or_(
                Invoice.invoice_number.ilike(pattern),
                Invoice.extracted_vendor_name.ilike(pattern),
                Invoice.extracted_po_number.ilike(pattern),
                Invoice.file_name.ilike(pattern),
            )
        )
    return db.scalars(q).all()


@router.get("/sample-files")
def list_sample_invoice_files(
    current_user: User = Depends(get_current_user),
):
    """List bundled sample invoice documents available for testing the full OCR + LangGraph pipeline."""
    sample_dir = Path(__file__).resolve().parents[2] / "seed" / "sample_invoices"
    if not sample_dir.exists():
        return []
    files = sorted(p.name for p in sample_dir.iterdir() if p.is_file() and p.suffix.lower() in ALLOWED_EXTENSIONS)
    return [{"filename": name} for name in files]


@router.post("/ingest-sample/{filename}", response_model=InvoiceDetailOut)
def ingest_sample_invoice(
    filename: str,
    background_tasks: BackgroundTasks,
    sync: bool = Query(default=False),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Ingest a bundled sample invoice through the exact same OCR + LangGraph workflow."""
    safe_file = Path(filename).name
    sample_path = Path(__file__).resolve().parents[2] / "seed" / "sample_invoices" / safe_file
    if not sample_path.exists() or sample_path.suffix.lower() not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=404, detail="Sample invoice file not found.")

    mime = "application/pdf" if sample_path.suffix.lower() == ".pdf" else f"image/{sample_path.suffix.lower().lstrip('.')}"
    return _persist_and_dispatch_invoice(
        db=db,
        background_tasks=background_tasks,
        raw_bytes=sample_path.read_bytes(),
        file_name=safe_file,
        mime_type=mime,
        current_user=current_user,
        sync=sync,
        source="sample_library",
    )


@router.get("/{invoice_id}", response_model=InvoiceDetailOut)
def get_invoice(
    invoice_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    inv = db.scalar(
        select(Invoice)
        .options(
            selectinload(Invoice.line_items),
            selectinload(Invoice.approval_decisions),
            selectinload(Invoice.agent_traces),
        )
        .where(Invoice.id == invoice_id)
    )
    if not inv:
        raise HTTPException(status_code=404, detail="Invoice not found.")
    return inv


@router.get("/{invoice_id}/file")
def get_invoice_file(
    invoice_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    inv = db.get(Invoice, invoice_id)
    if not inv or not Path(inv.file_path).exists():
        raise HTTPException(status_code=404, detail="Invoice document file not found.")
    return FileResponse(path=inv.file_path, media_type=inv.mime_type, filename=inv.file_name)


@router.patch("/{invoice_id}", response_model=InvoiceDetailOut)
def patch_invoice_metadata(
    invoice_id: uuid.UUID,
    payload: InvoicePatchRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    inv = db.get(Invoice, invoice_id)
    if not inv:
        raise HTTPException(status_code=404, detail="Invoice not found.")
    if inv.status in {"PROCESSING", "REJECTED", "PAID", "SCHEDULED_FOR_PAYMENT"}:
        raise HTTPException(status_code=409, detail=f"Cannot edit invoice metadata while it is in {inv.status} state.")

    before = {
        "vendor_id": str(inv.vendor_id) if inv.vendor_id else None,
        "extracted_po_number": inv.extracted_po_number,
        "invoice_number": inv.invoice_number,
    }
    ep = dict(inv.extracted_payload or {})
    overrides = dict(ep.get("_manual_overrides") or {})

    if "vendor_id" in payload.model_fields_set:
        inv.vendor_id = payload.vendor_id
        if payload.vendor_id is not None:
            overrides["vendor_id"] = str(payload.vendor_id)
        else:
            overrides.pop("vendor_id", None)
    if "extracted_po_number" in payload.model_fields_set:
        inv.extracted_po_number = payload.extracted_po_number
        ep["po_number"] = payload.extracted_po_number
        if payload.extracted_po_number:
            overrides["po_number"] = payload.extracted_po_number
        else:
            overrides.pop("po_number", None)
    if "invoice_number" in payload.model_fields_set:
        inv.invoice_number = payload.invoice_number
        ep["invoice_number"] = payload.invoice_number
        if payload.invoice_number:
            overrides["invoice_number"] = payload.invoice_number
        else:
            overrides.pop("invoice_number", None)

    ep["_manual_overrides"] = overrides
    inv.extracted_payload = ep

    log_audit_event(
        db=db,
        actor_type="USER",
        actor_id=current_user.email,
        action="INVOICE_METADATA_UPDATED",
        entity_type="INVOICE",
        entity_id=str(inv.id),
        before_state=before,
        after_state={
            "vendor_id": str(inv.vendor_id) if inv.vendor_id else None,
            "extracted_po_number": inv.extracted_po_number,
            "invoice_number": inv.invoice_number,
        },
        reason="Operator updated invoice reference fields before reprocessing.",
    )
    db.commit()
    return get_invoice(invoice_id, current_user, db)


@router.post("/{invoice_id}/reprocess", response_model=InvoiceDetailOut)
def reprocess_invoice(
    invoice_id: uuid.UUID,
    background_tasks: BackgroundTasks,
    sync: bool = Query(default=False),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    inv = db.get(Invoice, invoice_id)
    if not inv:
        raise HTTPException(status_code=404, detail="Invoice not found.")
    if inv.status == "PROCESSING":
        raise HTTPException(status_code=409, detail="Invoice processing is already in progress.")
    if inv.status in {"REJECTED", "PAID", "SCHEDULED_FOR_PAYMENT"}:
        raise HTTPException(status_code=409, detail=f"Cannot reprocess an invoice in {inv.status} state.")

    inv.status = "PROCESSING"
    log_audit_event(
        db=db,
        actor_type="USER",
        actor_id=current_user.email,
        action="INVOICE_REPROCESS_TRIGGERED",
        entity_type="INVOICE",
        entity_id=str(inv.id),
    )
    db.commit()

    if sync:
        _execute_workflow_with_retries(invoice_id)
    else:
        background_tasks.add_task(_bg_run_workflow, invoice_id)

    return get_invoice(invoice_id, current_user, db)
