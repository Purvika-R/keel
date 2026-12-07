from decimal import Decimal, InvalidOperation
import re
from typing import Any
import uuid

from rapidfuzz import fuzz
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.invoice import Invoice, InvoiceLineItem
from app.models.purchase_order import GoodsReceipt, POLineItem, PurchaseOrder


def _norm_po(val: str | None) -> str:
    if not val:
        return ""
    return re.sub(r"[^A-Z0-9]", "", val.upper())


def _safe_dec(val: Any) -> Decimal | None:
    if val is None or val == "":
        return None
    try:
        return Decimal(str(val).replace(",", "").strip())
    except (InvalidOperation, ValueError):
        return None


def match_purchase_order(
    db: Session,
    current_invoice_id: uuid.UUID,
    vendor_id: uuid.UUID | None,
    extracted_po_number: str | None,
    invoice_lines: list[dict[str, Any]],
    invoice_total: Decimal | None,
    price_pct_tol: Decimal,
    amount_abs_tol: Decimal,
) -> dict[str, Any]:
    """Deterministic 2-way & 3-way Purchase Order + Goods Receipt matching engine."""
    po: PurchaseOrder | None = None
    norm_po = _norm_po(extracted_po_number)

    if norm_po:
        all_pos = db.scalars(select(PurchaseOrder)).all()
        for cand in all_pos:
            if _norm_po(cand.po_number) == norm_po:
                po = cand
                break

    if po is None:
        return {
            "match_status": "UNMATCHED_NO_PO",
            "po_id": None,
            "po_number": extracted_po_number,
            "has_goods_receipts": False,
            "line_matches": [],
            "summary": (
                f"Purchase Order '{extracted_po_number}' not found in ERP master."
                if extracted_po_number
                else "Non-PO invoice (no PO number present)."
            ),
            "exception_codes": ["PO_NOT_FOUND" if extracted_po_number else "NO_PO_REFERENCE"],
        }

    exception_codes: list[str] = []
    if vendor_id and po.vendor_id != vendor_id:
        exception_codes.append("PO_VENDOR_MISMATCH")

    if po.status in {"CLOSED", "CANCELLED"}:
        exception_codes.append("PO_CLOSED_OR_CANCELLED")

    po_lines: list[POLineItem] = list(po.line_items)
    # Preload goods receipts per po_line_id
    grn_rows = db.execute(
        select(GoodsReceipt.po_line_id, func.coalesce(func.sum(GoodsReceipt.quantity_received), 0))
        .where(GoodsReceipt.po_id == po.id)
        .group_by(GoodsReceipt.po_line_id)
    ).all()
    received_by_line = {row[0]: Decimal(str(row[1])) for row in grn_rows}
    has_goods_receipts = any(qty > 0 for qty in received_by_line.values())

    # Preload prior invoiced quantities on the same PO lines (excluding rejected & current invoice)
    prior_rows = db.execute(
        select(InvoiceLineItem.matched_po_line_id, func.coalesce(func.sum(InvoiceLineItem.quantity), 0))
        .join(Invoice, InvoiceLineItem.invoice_id == Invoice.id)
        .where(
            Invoice.matched_po_id == po.id,
            Invoice.id != current_invoice_id,
            Invoice.status != "REJECTED",
            InvoiceLineItem.matched_po_line_id.is_not(None),
        )
        .group_by(InvoiceLineItem.matched_po_line_id)
    ).all()
    prior_billed_by_line = {row[0]: Decimal(str(row[1])) for row in prior_rows}

    line_matches: list[dict[str, Any]] = []
    has_hard_mismatch = False
    has_minor_variance = False

    for idx, inv_line in enumerate(invoice_lines, start=1):
        inv_sku = (inv_line.get("sku") or "").strip().upper()
        inv_desc = (inv_line.get("description") or "").strip()
        inv_qty = _safe_dec(inv_line.get("quantity"))
        inv_price = _safe_dec(inv_line.get("unit_price"))
        inv_line_total = _safe_dec(inv_line.get("line_total"))

        # Find best matching PO line
        matched_po_line: POLineItem | None = None
        best_desc_score = 0.0
        for pl in po_lines:
            if inv_sku and pl.sku and inv_sku == pl.sku.strip().upper():
                matched_po_line = pl
                best_desc_score = 100.0
                break
            score = fuzz.token_set_ratio(inv_desc.lower(), pl.description.lower())
            if score > best_desc_score:
                best_desc_score = score
                matched_po_line = pl

        if matched_po_line is None or best_desc_score < 55.0:
            has_hard_mismatch = True
            line_matches.append({
                "line_number": idx,
                "matched_po_line_id": None,
                "match_status": "UNMATCHED_LINE",
                "variance_amount": None,
                "variance_pct": None,
                "gl_code": None,
                "detail": f"Invoice line '{inv_desc}' does not match any item on PO {po.po_number}.",
            })
            continue

        po_qty = Decimal(str(matched_po_line.quantity_ordered))
        po_price = Decimal(str(matched_po_line.unit_price))
        received_qty = received_by_line.get(matched_po_line.id, Decimal("0"))
        prior_qty = prior_billed_by_line.get(matched_po_line.id, Decimal("0"))

        price_var_pct = 0.0
        amount_var = Decimal("0.00")
        issues: list[str] = []

        if inv_price is not None and po_price > 0:
            price_diff = inv_price - po_price
            price_var_pct = float((price_diff / po_price) * Decimal("100"))
            if inv_qty is not None:
                amount_var = (price_diff * inv_qty).quantize(Decimal("0.01"))
            if abs(Decimal(str(price_var_pct))) > price_pct_tol and abs(amount_var) > amount_abs_tol:
                issues.append(
                    f"Unit price ${inv_price} vs PO ${po_price} ({price_var_pct:+.2f}%, variance ${amount_var:+.2f})"
                )
                has_hard_mismatch = True
            elif abs(price_diff) > Decimal("0.01"):
                issues.append(f"Minor price variance {price_var_pct:+.2f}% within tolerance")
                has_minor_variance = True

        if inv_qty is not None:
            total_billed_qty = prior_qty + inv_qty
            if total_billed_qty > po_qty:
                issues.append(
                    f"Total billed qty ({total_billed_qty}, incl. prior {prior_qty}) exceeds PO ordered qty ({po_qty})"
                )
                if "OVERBILLED_PO" not in exception_codes:
                    exception_codes.append("OVERBILLED_PO")
                has_hard_mismatch = True
            if has_goods_receipts and total_billed_qty > received_qty:
                issues.append(
                    f"Billed qty ({total_billed_qty}) exceeds 3-way Goods Receipt qty ({received_qty})"
                )
                if "QUANTITY_NOT_RECEIVED" not in exception_codes:
                    exception_codes.append("QUANTITY_NOT_RECEIVED")
                has_hard_mismatch = True

        line_status = "MATCHED"
        if any("exceeds" in msg or "Unit price" in msg for msg in issues):
            line_status = "VARIANCE_EXCEEDED"
        elif issues:
            line_status = "WITHIN_TOLERANCE"

        line_matches.append({
            "line_number": idx,
            "matched_po_line_id": str(matched_po_line.id),
            "po_line_number": matched_po_line.line_number,
            "match_status": line_status,
            "variance_amount": float(amount_var),
            "variance_pct": round(price_var_pct, 2),
            "gl_code": matched_po_line.gl_code,
            "po_qty": float(po_qty),
            "received_qty": float(received_qty),
            "prior_billed_qty": float(prior_qty),
            "detail": "; ".join(issues) if issues else "Exact quantity & price match.",
        })

    if has_hard_mismatch:
        if "PO_VARIANCE_EXCEEDED" not in exception_codes and "OVERBILLED_PO" not in exception_codes and "QUANTITY_NOT_RECEIVED" not in exception_codes:
            exception_codes.append("PO_VARIANCE_EXCEEDED")
        match_status = "MISMATCH"
    elif not has_goods_receipts:
        match_status = "MATCHED_2WAY"
    elif has_minor_variance:
        match_status = "MATCHED_3WAY"
    else:
        match_status = "MATCHED_3WAY"

    # Also check header total vs PO total if invoice exceeds PO total beyond tolerance
    if invoice_total is not None and invoice_total > (po.total_amount + amount_abs_tol):
        if "PO_VARIANCE_EXCEEDED" not in exception_codes:
            exception_codes.append("PO_VARIANCE_EXCEEDED")
        match_status = "MISMATCH"

    return {
        "match_status": match_status,
        "po_id": str(po.id),
        "po_number": po.po_number,
        "po_total_amount": str(po.total_amount),
        "has_goods_receipts": has_goods_receipts,
        "line_matches": line_matches,
        "summary": f"PO {po.po_number}: {match_status} ({len(line_matches)} line(s) evaluated; 3-way GRN={'Yes' if has_goods_receipts else 'No'}).",
        "exception_codes": list(dict.fromkeys(exception_codes)),
    }
