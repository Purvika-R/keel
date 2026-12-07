import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.database import get_db
from app.models.invoice import Invoice
from app.models.user import User
from app.schemas.common import ApprovalDecisionOut, DecisionRequest, InvoiceSummaryOut
from app.services.approval_service import apply_human_decision


router = APIRouter(prefix="/api/approvals", tags=["approvals"])

REVIEW_QUEUE_STATUSES = ["EXCEPTION_HOLD", "PENDING_APPROVAL", "VENDOR_CLARIFICATION"]


@router.get("/queue", response_model=list[InvoiceSummaryOut])
def get_approval_queue(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return db.scalars(
        select(Invoice)
        .where(Invoice.status.in_(REVIEW_QUEUE_STATUSES))
        .order_by(desc(Invoice.risk_score), desc(Invoice.created_at))
    ).all()


@router.post("/{invoice_id}/decide", response_model=ApprovalDecisionOut)
def decide_invoice(
    invoice_id: uuid.UUID,
    payload: DecisionRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    inv = db.get(Invoice, invoice_id)
    if not inv:
        raise HTTPException(status_code=404, detail="Invoice not found.")
    return apply_human_decision(
        db=db,
        invoice=inv,
        user=current_user,
        decision=payload.decision,
        rationale=payload.rationale,
    )
