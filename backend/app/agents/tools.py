from decimal import Decimal
import json
import uuid

from langchain_core.tools import tool
from pydantic import AliasChoices, BaseModel, Field
from sqlalchemy import desc, select

from app.core.llm_factory import resolve_provider_config
from app.database import db_session
from app.models.invoice import Invoice, InvoiceLineItem
from app.models.policy import APSettings
from app.models.purchase_order import GoodsReceipt, PurchaseOrder
from app.models.vendor import Vendor
from app.services.rag_service import search_policies_rag


class VendorReferenceInput(BaseModel):
    vendor_reference: str = Field(
        description=(
            "Vendor master code or vendor name. Keel resolves this reference against the vendor master; "
            "do not pass a display name as an internal database ID."
        ),
        validation_alias=AliasChoices("vendor_reference", "vendor_code", "vendor_name"),
    )


class SimilarInvoicesInput(VendorReferenceInput):
    amount: float = Field(description="Invoice total amount to compare against vendor invoice history.")


def _resolve_vendor(db, vendor_ref: str) -> Vendor | None:
    ref = (vendor_ref or "").strip()
    if not ref:
        return None
    try:
        return db.get(Vendor, uuid.UUID(ref))
    except ValueError:
        pass
    by_code = db.scalar(select(Vendor).where(Vendor.vendor_code.ilike(ref)))
    if by_code:
        return by_code
    return db.scalar(select(Vendor).where(Vendor.name.ilike(f"%{ref}%")))


@tool(args_schema=VendorReferenceInput)
def lookup_vendor_history(vendor_reference: str) -> str:
    """Look up vendor profile and recent invoice history by vendor master code or vendor name; the reference is resolved to the master vendor ID."""
    with db_session() as db:
        vendor = _resolve_vendor(db, vendor_reference)
        if not vendor:
            return json.dumps({"found": False, "error": f"Vendor '{vendor_reference}' not found"})
        vid = vendor.id
        recent = db.scalars(
            select(Invoice)
            .where(Invoice.vendor_id == vid)
            .order_by(desc(Invoice.created_at))
            .limit(8)
        ).all()
        amounts = [float(inv.total_amount) for inv in recent if inv.total_amount is not None]
        avg_amt = round(sum(amounts) / len(amounts), 2) if amounts else None
        return json.dumps({
            "found": True,
            "vendor_id": str(vid),
            "vendor_code": vendor.vendor_code,
            "name": vendor.name,
            "status": vendor.status,
            "risk_tier": vendor.risk_tier,
            "w9_verified": vendor.w9_verified,
            "payment_terms_days": vendor.payment_terms_days,
            "bank_account_last4": vendor.bank_account_last4,
            "recent_invoice_count": len(recent),
            "average_recent_amount": avg_amt,
            "recent_invoices": [
                {
                    "invoice_number": inv.invoice_number,
                    "date": str(inv.invoice_date) if inv.invoice_date else None,
                    "total_amount": str(inv.total_amount) if inv.total_amount is not None else None,
                    "status": inv.status,
                    "exceptions": inv.exception_codes,
                }
                for inv in recent
            ],
        })


@tool
def lookup_purchase_order_details(po_number: str) -> str:
    """Look up a Purchase Order by PO number, including line items, 3-way goods receipts, and prior billed invoices."""
    with db_session() as db:
        po = db.scalar(select(PurchaseOrder).where(PurchaseOrder.po_number.ilike(po_number.strip())))
        if not po:
            return json.dumps({"found": False, "po_number": po_number})
        receipts = db.scalars(select(GoodsReceipt).where(GoodsReceipt.po_id == po.id)).all()
        prior_invs = db.scalars(
            select(Invoice).where(Invoice.matched_po_id == po.id, Invoice.status != "REJECTED")
        ).all()
        return json.dumps({
            "found": True,
            "po_number": po.po_number,
            "status": po.status,
            "vendor_id": str(po.vendor_id),
            "total_amount": str(po.total_amount),
            "department": po.department,
            "cost_center": po.cost_center,
            "lines": [
                {
                    "line_number": ln.line_number,
                    "sku": ln.sku,
                    "description": ln.description,
                    "quantity_ordered": str(ln.quantity_ordered),
                    "unit_price": str(ln.unit_price),
                    "line_total": str(ln.line_total),
                }
                for ln in po.line_items
            ],
            "goods_receipts": [
                {
                    "grn_number": r.grn_number,
                    "po_line_id": str(r.po_line_id),
                    "quantity_received": str(r.quantity_received),
                    "received_by": r.received_by,
                }
                for r in receipts
            ],
            "prior_invoices_against_po": [
                {
                    "invoice_number": inv.invoice_number,
                    "total_amount": str(inv.total_amount),
                    "status": inv.status,
                }
                for inv in prior_invs
            ],
        })


@tool
def search_ap_policies(query: str) -> str:
    """Search company Accounts Payable policies, tolerances, and vendor contract rules using pgvector RAG."""
    with db_session() as db:
        settings_row = db.get(APSettings, 1)
        provider_cfg = resolve_provider_config(settings_row)
        hits = search_policies_rag(db, query, provider_cfg, top_k=4)
        return json.dumps({"results": hits})


@tool(args_schema=SimilarInvoicesInput)
def check_similar_invoices(vendor_reference: str, amount: float) -> str:
    """Check vendor invoice patterns by vendor master code or name and invoice amount."""
    with db_session() as db:
        vendor = _resolve_vendor(db, vendor_reference)
        if not vendor:
            return json.dumps({"error": f"Vendor '{vendor_reference}' not found", "similar_amount_invoices": []})
        vid = vendor.id
        target = Decimal(str(amount))
        invs = db.scalars(
            select(Invoice)
            .where(Invoice.vendor_id == vid, Invoice.status != "REJECTED")
            .order_by(desc(Invoice.created_at))
            .limit(15)
        ).all()
        nearby = [
            {
                "id": str(inv.id),
                "invoice_number": inv.invoice_number,
                "invoice_date": str(inv.invoice_date) if inv.invoice_date else None,
                "total_amount": str(inv.total_amount) if inv.total_amount is not None else None,
                "status": inv.status,
            }
            for inv in invs
            if inv.total_amount is not None and abs(inv.total_amount - target) <= max(Decimal("500.00"), target * Decimal("0.25"))
        ]
        return json.dumps({"similar_amount_invoices": nearby, "total_vendor_invoices_checked": len(invs)})


@tool
def inspect_ocr_evidence(invoice_id: str, keyword: str) -> str:
    """Inspect lines in the raw OCR text of an invoice (by UUID or invoice_number) matching a keyword to verify extraction evidence."""
    with db_session() as db:
        inv = None
        try:
            inv = db.get(Invoice, uuid.UUID(invoice_id.strip()))
        except ValueError:
            inv = db.scalar(select(Invoice).where(Invoice.invoice_number.ilike(invoice_id.strip())))
        if not inv or not inv.ocr_text:
            return json.dumps({"found": False, "snippets": []})
        lines = inv.ocr_text.splitlines()
        kw = keyword.strip().lower()
        snippets = []
        for idx, line in enumerate(lines):
            if kw in line.lower():
                start = max(0, idx - 1)
                end = min(len(lines), idx + 2)
                snippets.append("\n".join(lines[start:end]))
        return json.dumps({"found": len(snippets) > 0, "snippets": snippets[:6]})


INVESTIGATION_TOOLS = [
    lookup_vendor_history,
    lookup_purchase_order_details,
    search_ap_policies,
    check_similar_invoices,
    inspect_ocr_evidence,
]
