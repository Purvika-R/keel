from datetime import datetime, timezone
from decimal import Decimal
import uuid

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.core.permissions import validate_human_approval_authority
from app.models.invoice import ApprovalDecision, Invoice
from app.models.user import User
from app.services.audit_service import log_audit_event


REVIEWABLE_STATUSES = {"PENDING_APPROVAL", "EXCEPTION_HOLD", "VENDOR_CLARIFICATION", "EXTRACTION_FAILED"}

STATUS_BY_DECISION = {
    "APPROVED": "APPROVED",
    "OVERRIDE_APPROVED": "APPROVED",
    "REJECTED": "REJECTED",
    "VENDOR_CLARIFICATION": "VENDOR_CLARIFICATION",
    "HOLD": "EXCEPTION_HOLD",
}


def apply_human_decision(
    db: Session,
    invoice: Invoice,
    user: User,
    decision: str,
    rationale: str,
) -> ApprovalDecision:
    """Enforce deterministic RBAC & policy authority and apply a human-in-the-loop decision."""
    if invoice.status not in REVIEWABLE_STATUSES:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Invoice decisions are not allowed while it is in '{invoice.status}' state.",
        )
    if invoice.status == "EXTRACTION_FAILED" and decision in {"APPROVED", "OVERRIDE_APPROVED"}:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An invoice with failed extraction must be corrected and reprocessed before approval.",
        )

    if not rationale or len(rationale.strip()) < 5:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="A clear rationale (at least 5 characters) is mandatory for audit traceability.",
        )

    vendor_status = invoice.vendor.status if invoice.vendor else None
    allowed, err_msg = validate_human_approval_authority(
        user_role=user.role,
        user_limit=Decimal(str(user.approval_limit_usd)),
        invoice_total=invoice.total_amount,
        exception_codes=list(invoice.exception_codes or []),
        decision=decision,
        vendor_status=vendor_status,
        required_role=invoice.assigned_approver_role,
    )
    if not allowed:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=err_msg)

    before_state = {
        "status": invoice.status,
        "requires_human_review": invoice.requires_human_review,
        "exception_codes": invoice.exception_codes,
    }

    new_status = STATUS_BY_DECISION[decision]
    invoice.status = new_status
    invoice.requires_human_review = new_status in {"EXCEPTION_HOLD", "PENDING_APPROVAL", "VENDOR_CLARIFICATION"}
    if new_status == "APPROVED":
        invoice.approved_at = datetime.now(timezone.utc)

    record = ApprovalDecision(
        invoice_id=invoice.id,
        decision=decision,
        decided_by_user_id=user.id,
        decided_by_label=f"{user.full_name} ({user.role})",
        is_automated=False,
        rules_triggered=list(invoice.exception_codes or []),
        rationale=rationale.strip(),
    )
    db.add(record)

    log_audit_event(
        db=db,
        actor_type="USER",
        actor_id=user.email,
        action=f"INVOICE_{decision}",
        entity_type="INVOICE",
        entity_id=str(invoice.id),
        before_state=before_state,
        after_state={"status": new_status, "decision": decision},
        reason=rationale.strip(),
    )
    db.commit()
    db.refresh(record)
    return record
