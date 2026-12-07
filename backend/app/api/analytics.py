from collections import Counter, defaultdict
import csv
from datetime import date, datetime
from decimal import Decimal
import io
import uuid

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import Response, StreamingResponse
from sqlalchemy import desc, or_, select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import get_current_user
from app.database import get_db
from app.models.audit import AuditLog
from app.models.invoice import Invoice
from app.models.payment import PaymentBatch
from app.models.user import User
from app.schemas.common import AuditLogOut
from app.services.report_service import generate_audit_compliance_pdf, generate_invoice_audit_dossier_pdf


router = APIRouter(prefix="/api/analytics", tags=["analytics"])


@router.get("/overview")
def get_overview(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    invoices = db.scalars(select(Invoice).options(selectinload(Invoice.vendor))).all()
    batches = db.scalars(select(PaymentBatch)).all()

    total_count = len(invoices)
    total_spend = sum((inv.total_amount or Decimal("0.00")) for inv in invoices if inv.status != "REJECTED")
    paid_spend = sum((inv.total_amount or Decimal("0.00")) for inv in invoices if inv.status == "PAID")
    pending_liability = sum(
        (inv.total_amount or Decimal("0.00"))
        for inv in invoices
        if inv.status in {"APPROVED", "AUTO_APPROVED", "PENDING_APPROVAL", "EXCEPTION_HOLD", "SCHEDULED_FOR_PAYMENT"}
    )

    auto_approved_count = sum(1 for inv in invoices if inv.status == "AUTO_APPROVED" or any(d.is_automated for d in inv.approval_decisions))
    stp_rate = round((auto_approved_count / total_count) * 100, 1) if total_count else 0.0
    exception_count = sum(1 for inv in invoices if inv.status in {"EXCEPTION_HOLD", "PENDING_APPROVAL", "VENDOR_CLARIFICATION"})

    status_counts = Counter(inv.status for inv in invoices)
    exception_counts = Counter(code for inv in invoices for code in (inv.exception_codes or []))

    # Spend by vendor
    vendor_spend: dict[str, Decimal] = defaultdict(lambda: Decimal("0.00"))
    for inv in invoices:
        if inv.status == "REJECTED":
            continue
        v_name = inv.vendor.name if inv.vendor else (inv.extracted_vendor_name or "Unmatched Vendor")
        vendor_spend[v_name] += inv.total_amount or Decimal("0.00")

    top_vendors = [
        {"vendor": name, "amount": float(amt)}
        for name, amt in sorted(vendor_spend.items(), key=lambda x: x[1], reverse=True)[:7]
    ]

    # AP Aging buckets (unpaid active invoices vs due_date)
    today = date.today()
    aging = {"Current / Not Due": Decimal("0.00"), "1-30 Days Overdue": Decimal("0.00"), "31-60 Days Overdue": Decimal("0.00"), "60+ Days Overdue": Decimal("0.00")}
    for inv in invoices:
        if inv.status in {"PAID", "REJECTED"} or inv.total_amount is None:
            continue
        if inv.due_date is None or inv.due_date >= today:
            aging["Current / Not Due"] += inv.total_amount
        else:
            days_past = (today - inv.due_date).days
            if days_past <= 30:
                aging["1-30 Days Overdue"] += inv.total_amount
            elif days_past <= 60:
                aging["31-60 Days Overdue"] += inv.total_amount
            else:
                aging["60+ Days Overdue"] += inv.total_amount

    # Average cycle time (created -> approved) in seconds
    cycle_seconds = [
        (inv.approved_at - inv.created_at).total_seconds()
        for inv in invoices
        if inv.approved_at is not None and inv.created_at is not None
    ]
    avg_cycle_minutes = round((sum(cycle_seconds) / len(cycle_seconds)) / 60.0, 2) if cycle_seconds else 0.0

    return {
        "kpis": {
            "total_invoices": total_count,
            "total_ap_volume": float(total_spend),
            "pending_liability": float(pending_liability),
            "settled_spend": float(paid_spend),
            "stp_rate_pct": stp_rate,
            "open_exceptions": exception_count,
            "avg_approval_cycle_mins": avg_cycle_minutes,
            "active_payment_batches": sum(1 for b in batches if b.status in {"DRAFT", "SUBMITTED_FOR_PAYMENT"}),
        },
        "status_breakdown": [{"status": k, "count": v} for k, v in status_counts.items()],
        "exception_breakdown": [{"code": k, "count": v} for k, v in exception_counts.most_common(8)],
        "spend_by_vendor": top_vendors,
        "aging_buckets": [{"bucket": k, "amount": float(v)} for k, v in aging.items()],
    }


@router.get("/audit-logs", response_model=list[AuditLogOut])
def get_audit_logs(
    entity_type: str | None = None,
    actor_type: str | None = None,
    action: str | None = None,
    search: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    limit: int = Query(default=150, le=500),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = select(AuditLog).order_by(desc(AuditLog.created_at)).limit(limit)
    if entity_type:
        q = q.where(AuditLog.entity_type == entity_type)
    if actor_type:
        q = q.where(AuditLog.actor_type == actor_type)
    if action:
        q = q.where(AuditLog.action.ilike(f"%{action.strip()}%"))
    if search:
        pattern = f"%{search.strip()}%"
        q = q.where(
            or_(
                AuditLog.actor_id.ilike(pattern),
                AuditLog.action.ilike(pattern),
                AuditLog.entity_id.ilike(pattern),
                AuditLog.reason.ilike(pattern),
            )
        )
    if date_from:
        q = q.where(AuditLog.created_at >= datetime.combine(date_from, datetime.min.time()))
    if date_to:
        q = q.where(AuditLog.created_at <= datetime.combine(date_to, datetime.max.time()))
    return db.scalars(q).all()


@router.get("/export-csv")
def export_invoices_csv(
    status: str | None = None,
    search: str | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = select(Invoice).options(selectinload(Invoice.vendor)).order_by(desc(Invoice.created_at))
    if status:
        q = q.where(Invoice.status == status)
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
    invoices = db.scalars(q).all()
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["id", "invoice_number", "vendor_name", "po_number", "invoice_date", "due_date", "currency", "total_amount", "status", "risk_score", "exceptions"])
    for inv in invoices:
        writer.writerow([
            str(inv.id),
            inv.invoice_number or "",
            inv.vendor.name if inv.vendor else (inv.extracted_vendor_name or ""),
            inv.extracted_po_number or "",
            str(inv.invoice_date or ""),
            str(inv.due_date or ""),
            inv.currency,
            str(inv.total_amount or ""),
            inv.status,
            inv.risk_score,
            "|".join(inv.exception_codes or []),
        ])
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=keel_ap_ledger_report.csv"},
    )


@router.get("/audit-report/csv")
def export_audit_logs_csv(
    entity_type: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    q = select(AuditLog).order_by(desc(AuditLog.created_at)).limit(1000)
    if entity_type:
        q = q.where(AuditLog.entity_type == entity_type)
    if date_from:
        q = q.where(AuditLog.created_at >= datetime.combine(date_from, datetime.min.time()))
    if date_to:
        q = q.where(AuditLog.created_at <= datetime.combine(date_to, datetime.max.time()))
    logs = db.scalars(q).all()

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["timestamp_utc", "actor_type", "actor_id", "action", "entity_type", "entity_id", "reason", "trace_id"])
    for lg in logs:
        writer.writerow([
            lg.created_at.isoformat(),
            lg.actor_type,
            lg.actor_id,
            lg.action,
            lg.entity_type,
            lg.entity_id,
            lg.reason or "",
            lg.trace_id or "",
        ])
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=keel_ap_audit_trail.csv"},
    )


@router.get("/audit-report/pdf")
def export_audit_compliance_pdf(
    date_from: date | None = None,
    date_to: date | None = None,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    pdf_bytes = generate_audit_compliance_pdf(db, date_from=date_from, date_to=date_to)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": "attachment; filename=keel_ap_audit_compliance_report.pdf"},
    )


@router.get("/invoices/{invoice_id}/dossier-pdf")
def export_invoice_dossier_pdf(
    invoice_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    inv = db.scalar(
        select(Invoice)
        .options(
            selectinload(Invoice.vendor),
            selectinload(Invoice.line_items),
            selectinload(Invoice.approval_decisions),
            selectinload(Invoice.agent_traces),
        )
        .where(Invoice.id == invoice_id)
    )
    if not inv:
        raise HTTPException(status_code=404, detail="Invoice not found.")
    pdf_bytes = generate_invoice_audit_dossier_pdf(db, inv)
    fname = f"keel_dossier_{(inv.invoice_number or str(inv.id)[:8]).replace('/', '_')}.pdf"
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f"attachment; filename={fname}"},
    )
