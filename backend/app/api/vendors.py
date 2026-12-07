import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.llm_factory import resolve_provider_config
from app.database import get_db
from app.models.policy import APSettings
from app.models.user import User
from app.models.vendor import Vendor
from app.schemas.common import VendorCreate, VendorOut
from app.services.audit_service import log_audit_event
from app.services.rag_service import embed_text_safe


router = APIRouter(prefix="/api/vendors", tags=["vendors"])


class VendorStatusPatch(BaseModel):
    status: str | None = None
    w9_verified: bool | None = None
    bank_account_last4: str | None = None
    risk_tier: str | None = None
    payment_terms_days: int | None = None
    notes: str | None = None


@router.get("", response_model=list[VendorOut])
def list_vendors(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return db.scalars(select(Vendor).order_by(Vendor.name.asc())).all()


@router.post("", response_model=VendorOut)
def create_vendor(
    payload: VendorCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if current_user.role not in {"DEPARTMENT_MANAGER", "FINANCE_CONTROLLER", "ADMIN"}:
        raise HTTPException(status_code=403, detail="Insufficient permissions to onboard vendors.")

    existing = db.scalar(select(Vendor).where(Vendor.vendor_code == payload.vendor_code))
    if existing:
        raise HTTPException(status_code=409, detail=f"Vendor code '{payload.vendor_code}' already exists.")

    settings_row = db.get(APSettings, 1)
    provider_cfg = resolve_provider_config(settings_row)
    profile_txt = f"{payload.name} {payload.legal_name or ''} {' '.join(payload.aliases)} {payload.tax_id or ''} {payload.email_domain or ''}"

    vendor = Vendor(
        **payload.model_dump(),
        profile_embedding=embed_text_safe(profile_txt, provider_cfg),
    )
    db.add(vendor)
    db.flush()
    log_audit_event(
        db=db,
        actor_type="USER",
        actor_id=current_user.email,
        action="VENDOR_CREATED",
        entity_type="VENDOR",
        entity_id=str(vendor.id),
        after_state={"vendor_code": vendor.vendor_code, "name": vendor.name, "status": vendor.status},
    )
    db.commit()
    db.refresh(vendor)
    return vendor


@router.patch("/{vendor_id}", response_model=VendorOut)
def update_vendor(
    vendor_id: uuid.UUID,
    payload: VendorStatusPatch,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if current_user.role not in {"FINANCE_CONTROLLER", "ADMIN"}:
        raise HTTPException(status_code=403, detail="Only Finance Controller or Admin may modify vendor compliance/bank master.")

    vendor = db.get(Vendor, vendor_id)
    if not vendor:
        raise HTTPException(status_code=404, detail="Vendor not found.")

    before = {
        "status": vendor.status,
        "w9_verified": vendor.w9_verified,
        "bank_account_last4": vendor.bank_account_last4,
        "risk_tier": vendor.risk_tier,
    }
    if payload.status is not None:
        if payload.status not in {"ACTIVE", "ON_HOLD", "BLOCKED"}:
            raise HTTPException(status_code=400, detail="Status must be ACTIVE, ON_HOLD, or BLOCKED.")
        vendor.status = payload.status
    if payload.w9_verified is not None:
        vendor.w9_verified = payload.w9_verified
    if payload.bank_account_last4 is not None:
        digits = "".join(ch for ch in payload.bank_account_last4 if ch.isdigit())
        if payload.bank_account_last4 and len(digits) < 4:
            raise HTTPException(status_code=400, detail="Bank account last 4 must contain 4 digits.")
        vendor.bank_account_last4 = digits[-4:] if digits else None
    if payload.risk_tier is not None:
        if payload.risk_tier not in {"LOW", "MEDIUM", "HIGH"}:
            raise HTTPException(status_code=400, detail="Risk tier must be LOW, MEDIUM, or HIGH.")
        vendor.risk_tier = payload.risk_tier
    if payload.payment_terms_days is not None:
        vendor.payment_terms_days = payload.payment_terms_days
    if payload.notes is not None:
        vendor.notes = payload.notes

    log_audit_event(
        db=db,
        actor_type="USER",
        actor_id=current_user.email,
        action="VENDOR_MASTER_UPDATED",
        entity_type="VENDOR",
        entity_id=str(vendor.id),
        before_state=before,
        after_state={
            "status": vendor.status,
            "w9_verified": vendor.w9_verified,
            "bank_account_last4": vendor.bank_account_last4,
            "risk_tier": vendor.risk_tier,
        },
        reason=payload.notes,
    )
    db.commit()
    db.refresh(vendor)
    return vendor
