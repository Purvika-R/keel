from datetime import date, datetime, timezone
from decimal import Decimal
import uuid

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.invoice import Invoice
from app.models.payment import PaymentBatch, PaymentItem
from app.models.user import User
from app.services.audit_service import log_audit_event


ELIGIBLE_INVOICE_STATUSES = {"APPROVED", "AUTO_APPROVED"}


def create_payment_batch(
    db: Session,
    invoice_ids: list[uuid.UUID],
    payment_method: str,
    scheduled_date: date,
    notes: str | None,
    user: User,
) -> PaymentBatch:
    """Create a DRAFT payment batch from deterministically verified APPROVED invoices."""
    if not invoice_ids:
        raise HTTPException(status_code=400, detail="At least one approved invoice is required.")

    unique_ids = list(dict.fromkeys(invoice_ids))
    invoices = db.scalars(select(Invoice).where(Invoice.id.in_(unique_ids))).all()
    if len(invoices) != len(unique_ids):
        raise HTTPException(status_code=404, detail="One or more invoice IDs were not found.")

    currencies = {inv.currency for inv in invoices}
    if len(currencies) > 1:
        raise HTTPException(status_code=400, detail="All invoices in a payment batch must share the same currency.")

    total_amount = Decimal("0.00")
    for inv in invoices:
        if inv.status not in ELIGIBLE_INVOICE_STATUSES:
            raise HTTPException(
                status_code=409,
                detail=f"Invoice {inv.invoice_number or inv.id} is '{inv.status}' and not eligible for payment.",
            )
        if (
            not inv.vendor_id
            or not inv.vendor
            or inv.vendor.status != "ACTIVE"
            or not inv.vendor.w9_verified
        ):
            raise HTTPException(
                status_code=409,
                detail=f"Invoice {inv.invoice_number or inv.id} requires an ACTIVE vendor with a verified W-9 before payment.",
            )
        if inv.total_amount is None or inv.total_amount <= Decimal("0.00"):
            raise HTTPException(
                status_code=400,
                detail=f"Invoice {inv.invoice_number or inv.id} does not have a valid positive total amount.",
            )
        existing_item = db.scalar(select(PaymentItem).where(PaymentItem.invoice_id == inv.id))
        if existing_item:
            raise HTTPException(
                status_code=409,
                detail=f"Invoice {inv.invoice_number or inv.id} is already assigned to a payment batch.",
            )
        total_amount += Decimal(str(inv.total_amount))

    batch_number = f"PAY-{datetime.now(timezone.utc).strftime('%Y%m%d')}-{str(uuid.uuid4())[:6].upper()}"
    batch = PaymentBatch(
        batch_number=batch_number,
        status="DRAFT",
        currency=next(iter(currencies)),
        total_amount=total_amount,
        invoice_count=len(invoices),
        payment_method=payment_method,
        scheduled_date=scheduled_date,
        notes=notes,
        created_by_id=user.id,
        created_by_label=f"{user.full_name} ({user.role})",
    )
    db.add(batch)
    db.flush()

    for inv in invoices:
        db.add(
            PaymentItem(
                batch_id=batch.id,
                invoice_id=inv.id,
                vendor_id=inv.vendor_id,
                amount=inv.total_amount,
                status="PENDING",
                remittance_note=f"INV {inv.invoice_number or inv.file_name}",
            )
        )
        inv.status = "SCHEDULED_FOR_PAYMENT"

    log_audit_event(
        db=db,
        actor_type="USER",
        actor_id=user.email,
        action="PAYMENT_BATCH_CREATED",
        entity_type="PAYMENT_BATCH",
        entity_id=str(batch.id),
        after_state={
            "batch_number": batch_number,
            "status": "DRAFT",
            "total_amount": str(total_amount),
            "invoice_count": len(invoices),
        },
        reason=notes or "Created payment batch from approved invoices.",
    )
    db.commit()
    db.refresh(batch)
    return batch


def submit_payment_batch(db: Session, batch: PaymentBatch, user: User) -> PaymentBatch:
    """Move a DRAFT batch to SUBMITTED_FOR_PAYMENT (still unconfirmed)."""
    if user.role not in {"DEPARTMENT_MANAGER", "FINANCE_CONTROLLER", "ADMIN"}:
        raise HTTPException(status_code=403, detail="Only Managers or Finance Controllers can submit payment batches.")
    if batch.status != "DRAFT":
        raise HTTPException(status_code=409, detail=f"Batch is '{batch.status}', expected 'DRAFT'.")

    batch.status = "SUBMITTED_FOR_PAYMENT"
    for item in batch.items:
        item.status = "SUBMITTED"

    log_audit_event(
        db=db,
        actor_type="USER",
        actor_id=user.email,
        action="PAYMENT_BATCH_SUBMITTED",
        entity_type="PAYMENT_BATCH",
        entity_id=str(batch.id),
        before_state={"status": "DRAFT"},
        after_state={"status": "SUBMITTED_FOR_PAYMENT"},
        reason="Batch released for bank/treasury execution; awaiting external settlement confirmation.",
    )
    db.commit()
    db.refresh(batch)
    return batch


def confirm_payment_batch_settled(
    db: Session,
    batch: PaymentBatch,
    external_payment_ref: str,
    user: User,
) -> PaymentBatch:
    """Explicit settlement confirmation required before marking payments/invoices as PAID."""
    if user.role not in {"FINANCE_CONTROLLER", "ADMIN"}:
        raise HTTPException(
            status_code=403,
            detail="Only Finance Controller or Admin can confirm final payment settlement.",
        )
    if batch.status != "SUBMITTED_FOR_PAYMENT":
        raise HTTPException(
            status_code=409,
            detail=f"Batch must be in 'SUBMITTED_FOR_PAYMENT' before confirmation (current: '{batch.status}').",
        )
    if not external_payment_ref or len(external_payment_ref.strip()) < 4:
        raise HTTPException(
            status_code=400,
            detail="An external bank/wire/ACH confirmation reference is required.",
        )

    now = datetime.now(timezone.utc)
    batch.status = "CONFIRMED_PAID"
    batch.external_payment_ref = external_payment_ref.strip()
    batch.confirmed_by_id = user.id
    batch.confirmed_by_label = f"{user.full_name} ({user.role})"
    batch.confirmed_at = now

    for item in batch.items:
        item.status = "PAID"
        if item.invoice:
            item.invoice.status = "PAID"
            item.invoice.paid_at = now

    log_audit_event(
        db=db,
        actor_type="USER",
        actor_id=user.email,
        action="PAYMENT_BATCH_CONFIRMED_PAID",
        entity_type="PAYMENT_BATCH",
        entity_id=str(batch.id),
        before_state={"status": "SUBMITTED_FOR_PAYMENT"},
        after_state={"status": "CONFIRMED_PAID", "external_payment_ref": batch.external_payment_ref},
        reason=f"Explicit treasury confirmation ref: {batch.external_payment_ref}",
    )
    db.commit()
    db.refresh(batch)
    return batch


def cancel_payment_batch(db: Session, batch: PaymentBatch, user: User, reason: str) -> PaymentBatch:
    """Cancel an unconfirmed batch and return invoices to their prior approved state."""
    if batch.status == "CONFIRMED_PAID":
        raise HTTPException(status_code=409, detail="Cannot cancel an already confirmed/settled payment batch.")
    if batch.status == "CANCELLED":
        return batch
    if batch.status == "SUBMITTED_FOR_PAYMENT" and user.role not in {"DEPARTMENT_MANAGER", "FINANCE_CONTROLLER", "ADMIN"}:
        raise HTTPException(status_code=403, detail="Only Managers or Finance Controllers can cancel a submitted payment batch.")

    prev_status = batch.status
    for item in list(batch.items):
        if item.invoice and item.invoice.status == "SCHEDULED_FOR_PAYMENT":
            was_auto = any(d.decision == "AUTO_APPROVED" and d.is_automated for d in item.invoice.approval_decisions)
            has_manual_approve = any(not d.is_automated and d.decision in {"APPROVED", "OVERRIDE_APPROVED"} for d in item.invoice.approval_decisions)
            item.invoice.status = "AUTO_APPROVED" if (was_auto and not has_manual_approve) else "APPROVED"
        db.delete(item)

    batch.status = "CANCELLED"
    log_audit_event(
        db=db,
        actor_type="USER",
        actor_id=user.email,
        action="PAYMENT_BATCH_CANCELLED",
        entity_type="PAYMENT_BATCH",
        entity_id=str(batch.id),
        before_state={"status": prev_status},
        after_state={"status": "CANCELLED"},
        reason=reason,
    )
    db.commit()
    db.refresh(batch)
    return batch
