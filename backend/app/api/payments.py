import csv
import io
import uuid

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy import desc, select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import get_current_user
from app.database import get_db
from app.models.invoice import Invoice
from app.models.payment import PaymentBatch, PaymentItem
from app.models.user import User
from app.schemas.common import (
    InvoiceSummaryOut,
    PaymentBatchCancelRequest,
    PaymentBatchCreate,
    PaymentBatchOut,
    PaymentConfirmRequest,
)
from app.services.payment_service import (
    ELIGIBLE_INVOICE_STATUSES,
    cancel_payment_batch,
    confirm_payment_batch_settled,
    create_payment_batch,
    submit_payment_batch,
)


router = APIRouter(prefix="/api/payments", tags=["payments"])


@router.get("/eligible", response_model=list[InvoiceSummaryOut])
def list_eligible_invoices(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    batched_ids = select(PaymentItem.invoice_id)
    return db.scalars(
        select(Invoice)
        .where(Invoice.status.in_(ELIGIBLE_INVOICE_STATUSES), Invoice.id.not_in(batched_ids))
        .order_by(Invoice.due_date.asc().nulls_last(), Invoice.created_at.asc())
    ).all()


@router.get("/batches", response_model=list[PaymentBatchOut])
def list_payment_batches(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return db.scalars(
        select(PaymentBatch)
        .options(
            selectinload(PaymentBatch.items).selectinload(PaymentItem.invoice),
            selectinload(PaymentBatch.items).selectinload(PaymentItem.vendor),
        )
        .order_by(desc(PaymentBatch.created_at))
    ).all()


@router.post("/batches", response_model=PaymentBatchOut)
def create_batch(
    payload: PaymentBatchCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    batch = create_payment_batch(
        db=db,
        invoice_ids=payload.invoice_ids,
        payment_method=payload.payment_method,
        scheduled_date=payload.scheduled_date,
        notes=payload.notes,
        user=current_user,
    )
    return db.scalar(
        select(PaymentBatch)
        .options(
            selectinload(PaymentBatch.items).selectinload(PaymentItem.invoice),
            selectinload(PaymentBatch.items).selectinload(PaymentItem.vendor),
        )
        .where(PaymentBatch.id == batch.id)
    )


@router.post("/batches/{batch_id}/submit", response_model=PaymentBatchOut)
def submit_batch(
    batch_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    batch = db.scalar(
        select(PaymentBatch)
        .options(
            selectinload(PaymentBatch.items).selectinload(PaymentItem.invoice),
            selectinload(PaymentBatch.items).selectinload(PaymentItem.vendor),
        )
        .where(PaymentBatch.id == batch_id)
    )
    if not batch:
        raise HTTPException(status_code=404, detail="Payment batch not found.")
    return submit_payment_batch(db=db, batch=batch, user=current_user)


@router.post("/batches/{batch_id}/confirm", response_model=PaymentBatchOut)
def confirm_batch(
    batch_id: uuid.UUID,
    payload: PaymentConfirmRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    batch = db.scalar(
        select(PaymentBatch)
        .options(
            selectinload(PaymentBatch.items).selectinload(PaymentItem.invoice),
            selectinload(PaymentBatch.items).selectinload(PaymentItem.vendor),
        )
        .where(PaymentBatch.id == batch_id)
    )
    if not batch:
        raise HTTPException(status_code=404, detail="Payment batch not found.")
    return confirm_payment_batch_settled(
        db=db,
        batch=batch,
        external_payment_ref=payload.external_payment_ref,
        user=current_user,
    )


@router.post("/batches/{batch_id}/cancel", response_model=PaymentBatchOut)
def cancel_batch(
    batch_id: uuid.UUID,
    payload: PaymentBatchCancelRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    batch = db.scalar(
        select(PaymentBatch)
        .options(
            selectinload(PaymentBatch.items).selectinload(PaymentItem.invoice),
            selectinload(PaymentBatch.items).selectinload(PaymentItem.vendor),
        )
        .where(PaymentBatch.id == batch_id)
    )
    if not batch:
        raise HTTPException(status_code=404, detail="Payment batch not found.")
    return cancel_payment_batch(db=db, batch=batch, user=current_user, reason=payload.reason)


@router.get("/batches/{batch_id}/export")
def export_batch_csv(
    batch_id: uuid.UUID,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    batch = db.scalar(
        select(PaymentBatch)
        .options(selectinload(PaymentBatch.items).selectinload(PaymentItem.vendor))
        .where(PaymentBatch.id == batch_id)
    )
    if not batch:
        raise HTTPException(status_code=404, detail="Payment batch not found.")

    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["batch_number", "payment_method", "scheduled_date", "vendor_code", "vendor_name", "bank_last4", "amount", "currency", "remittance_note", "status"])
    for item in batch.items:
        writer.writerow([
            batch.batch_number,
            batch.payment_method,
            str(batch.scheduled_date),
            item.vendor.vendor_code if item.vendor else "",
            item.vendor.name if item.vendor else "",
            item.vendor.bank_account_last4 if item.vendor else "",
            str(item.amount),
            batch.currency,
            item.remittance_note or "",
            item.status,
        ])
    buf.seek(0)
    return StreamingResponse(
        iter([buf.getvalue()]),
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={batch.batch_number}.csv"},
    )
