from datetime import date
from decimal import Decimal, ROUND_HALF_UP
import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import desc, func, select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import get_current_user
from app.database import get_db
from app.models.purchase_order import GoodsReceipt, POLineItem, PurchaseOrder
from app.models.user import User
from app.models.vendor import Vendor
from app.schemas.common import GoodsReceiptCreate, GoodsReceiptOut, PurchaseOrderCreate, PurchaseOrderOut
from app.services.audit_service import log_audit_event


router = APIRouter(prefix="/api/purchase-orders", tags=["purchase-orders"])


@router.get("", response_model=list[PurchaseOrderOut])
def list_purchase_orders(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return db.scalars(
        select(PurchaseOrder)
        .options(
            selectinload(PurchaseOrder.vendor),
            selectinload(PurchaseOrder.line_items),
            selectinload(PurchaseOrder.goods_receipts),
        )
        .order_by(desc(PurchaseOrder.ordered_at))
    ).all()


@router.post("", response_model=PurchaseOrderOut)
def create_purchase_order(
    payload: PurchaseOrderCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    if current_user.role not in {"DEPARTMENT_MANAGER", "FINANCE_CONTROLLER", "ADMIN"}:
        raise HTTPException(status_code=403, detail="Only Managers, Finance Controllers, or Admins can issue Purchase Orders.")

    vendor = db.get(Vendor, payload.vendor_id)
    if not vendor:
        raise HTTPException(status_code=404, detail="Vendor not found.")
    if vendor.status == "BLOCKED":
        raise HTTPException(status_code=409, detail="Cannot issue Purchase Order for a BLOCKED vendor.")

    existing = db.scalar(select(PurchaseOrder).where(PurchaseOrder.po_number == payload.po_number.strip()))
    if existing:
        raise HTTPException(status_code=409, detail=f"PO '{payload.po_number}' already exists.")

    subtotal = Decimal("0.00")
    po_lines: list[POLineItem] = []
    for idx, ln in enumerate(payload.line_items, start=1):
        if ln.quantity_ordered <= 0 or ln.unit_price < 0:
            raise HTTPException(status_code=400, detail=f"Line {idx} must have positive quantity and non-negative price.")
        line_total = (ln.quantity_ordered * ln.unit_price).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        subtotal += line_total
        po_lines.append(
            POLineItem(
                line_number=idx,
                sku=ln.sku,
                description=ln.description,
                quantity_ordered=ln.quantity_ordered,
                unit_price=ln.unit_price,
                line_total=line_total,
                gl_code=ln.gl_code or vendor.default_gl_code,
            )
        )

    tax = payload.tax_amount.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    total = (subtotal + tax).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

    po = PurchaseOrder(
        po_number=payload.po_number.strip(),
        vendor_id=vendor.id,
        status="OPEN",
        currency=payload.currency.upper()[:8],
        subtotal=subtotal,
        tax_amount=tax,
        total_amount=total,
        cost_center=payload.cost_center,
        department=payload.department,
        requester_name=payload.requester_name or current_user.full_name,
        ordered_at=payload.ordered_at or date.today(),
        expected_delivery_at=payload.expected_delivery_at,
        notes=payload.notes,
        line_items=po_lines,
    )
    db.add(po)
    db.flush()

    log_audit_event(
        db=db,
        actor_type="USER",
        actor_id=current_user.email,
        action="PURCHASE_ORDER_CREATED",
        entity_type="PURCHASE_ORDER",
        entity_id=str(po.id),
        after_state={"po_number": po.po_number, "vendor": vendor.name, "total_amount": str(total)},
    )
    db.commit()
    return db.scalar(
        select(PurchaseOrder)
        .options(
            selectinload(PurchaseOrder.vendor),
            selectinload(PurchaseOrder.line_items),
            selectinload(PurchaseOrder.goods_receipts),
        )
        .where(PurchaseOrder.id == po.id)
    )


@router.post("/{po_id}/receipts", response_model=GoodsReceiptOut)
def record_goods_receipt(
    po_id: uuid.UUID,
    payload: GoodsReceiptCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    po = db.scalar(
        select(PurchaseOrder)
        .options(selectinload(PurchaseOrder.line_items), selectinload(PurchaseOrder.goods_receipts))
        .where(PurchaseOrder.id == po_id)
    )
    if not po:
        raise HTTPException(status_code=404, detail="Purchase Order not found.")
    if po.status in {"CLOSED", "CANCELLED"}:
        raise HTTPException(status_code=409, detail=f"Cannot record receipt on {po.status} PO.")
    if payload.quantity_received <= 0:
        raise HTTPException(status_code=400, detail="Received quantity must be greater than zero.")

    po_line = next((ln for ln in po.line_items if ln.id == payload.po_line_id), None)
    if not po_line:
        raise HTTPException(status_code=404, detail="PO line item not found on this Purchase Order.")

    grn_no = (payload.grn_number or "").strip() or f"GRN-{po.po_number[-4:]}-{str(uuid.uuid4())[:4].upper()}"
    grn = GoodsReceipt(
        grn_number=grn_no,
        po_id=po.id,
        po_line_id=po_line.id,
        quantity_received=payload.quantity_received,
        received_by=(payload.received_by or current_user.full_name).strip(),
        notes=payload.notes,
    )
    db.add(grn)
    db.flush()

    # Recalculate PO receiving status deterministically
    rec_rows = db.execute(
        select(GoodsReceipt.po_line_id, func.coalesce(func.sum(GoodsReceipt.quantity_received), 0))
        .where(GoodsReceipt.po_id == po.id)
        .group_by(GoodsReceipt.po_line_id)
    ).all()
    rec_by_line = {row[0]: Decimal(str(row[1])) for row in rec_rows}

    all_full = all(rec_by_line.get(ln.id, Decimal("0")) >= ln.quantity_ordered for ln in po.line_items)
    any_rec = any(qty > 0 for qty in rec_by_line.values())
    prev_status = po.status
    po.status = "FULLY_RECEIVED" if all_full else ("PARTIALLY_RECEIVED" if any_rec else "OPEN")

    log_audit_event(
        db=db,
        actor_type="USER",
        actor_id=current_user.email,
        action="GOODS_RECEIPT_RECORDED",
        entity_type="PURCHASE_ORDER",
        entity_id=str(po.id),
        before_state={"status": prev_status},
        after_state={"status": po.status, "grn_number": grn_no, "qty": str(payload.quantity_received)},
        reason=payload.notes or f"Recorded GRN {grn_no}",
    )
    db.commit()
    db.refresh(grn)
    return grn
