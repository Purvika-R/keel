from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from pathlib import Path
import sys
import uuid

from PIL import Image, ImageDraw, ImageFont
from reportlab.lib.pagesizes import LETTER
from reportlab.pdfgen import canvas
from sqlalchemy import select

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.core.llm_factory import resolve_provider_config
from app.core.security import hash_password
from app.database import db_session, verify_schema
from app.models.policy import APSettings, PolicyDocument
from app.models.purchase_order import GoodsReceipt, POLineItem, PurchaseOrder
from app.models.user import User
from app.models.vendor import Vendor
from app.services.rag_service import embed_text_safe, index_policy_document


SAMPLE_DIR = ROOT / "seed" / "sample_invoices"


def _draw_pdf_invoice(
    path: Path,
    vendor_name: str,
    vendor_address: str,
    tax_id: str,
    vendor_email: str,
    bank_last4: str,
    invoice_number: str,
    po_number: str | None,
    inv_date: str,
    due_date: str,
    lines: list[tuple[str, str, str, str, str]],
    subtotal: str,
    tax: str,
    total: str,
) -> None:
    c = canvas.Canvas(str(path), pagesize=LETTER)
    width, height = LETTER

    c.setFont("Helvetica-Bold", 18)
    c.drawString(50, height - 55, vendor_name)
    c.setFont("Helvetica", 9.5)
    c.drawString(50, height - 72, vendor_address)
    c.drawString(50, height - 86, f"Tax ID: {tax_id}  |  Billing: {vendor_email}")
    c.drawString(50, height - 100, f"Remittance Bank Account: ****{bank_last4}")

    c.setFont("Helvetica-Bold", 16)
    c.drawRightString(width - 50, height - 55, "INVOICE")
    c.setFont("Helvetica", 10)
    c.drawRightString(width - 50, height - 74, f"Invoice #: {invoice_number}")
    if po_number:
        c.drawRightString(width - 50, height - 88, f"PO Number: {po_number}")
    c.drawRightString(width - 50, height - 102, f"Invoice Date: {inv_date}")
    c.drawRightString(width - 50, height - 116, f"Due Date: {due_date}")

    c.line(50, height - 135, width - 50, height - 135)
    c.setFont("Helvetica-Bold", 10)
    c.drawString(50, height - 155, "Bill To: Keel Operations Inc. — Accounts Payable Dept, 450 Sansome St, San Francisco, CA")

    y = height - 190
    c.setFont("Helvetica-Bold", 9.5)
    c.drawString(50, y, "SKU")
    c.drawString(125, y, "Description")
    c.drawRightString(390, y, "Qty")
    c.drawRightString(470, y, "Unit Price")
    c.drawRightString(width - 50, y, "Line Total")
    y -= 8
    c.line(50, y, width - 50, y)
    y -= 18

    c.setFont("Helvetica", 9.5)
    for sku, desc, qty, price, ltotal in lines:
        c.drawString(50, y, sku)
        c.drawString(125, y, desc[:42])
        c.drawRightString(390, y, qty)
        c.drawRightString(470, y, f"${price}")
        c.drawRightString(width - 50, y, f"${ltotal}")
        y -= 18

    y -= 12
    c.line(350, y, width - 50, y)
    y -= 20
    c.setFont("Helvetica", 10)
    c.drawRightString(470, y, "Subtotal:")
    c.drawRightString(width - 50, y, f"${subtotal}")
    y -= 16
    c.drawRightString(470, y, "Tax:")
    c.drawRightString(width - 50, y, f"${tax}")
    y -= 18
    c.setFont("Helvetica-Bold", 11.5)
    c.drawRightString(470, y, "Total Due (USD):")
    c.drawRightString(width - 50, y, f"${total}")

    c.save()


def _draw_scanned_png_invoice(path: Path) -> None:
    """Create a realistic scanned PNG invoice for Tesseract OCR + BEC bank mismatch testing."""
    img = Image.new("RGB", (1200, 1500), color=(250, 249, 245))
    draw = ImageDraw.Draw(img)
    font_lg = ImageFont.load_default()

    lines = [
        "NORTHSTAR CLOUD INFRASTRUCTURE LLC",
        "1200 Westlake Ave N, Seattle, WA 98109",
        "Tax ID: 91-4829104   Email: billing@northstarcloud.io",
        "---------------------------------------------------------------",
        "INVOICE #: NS-2026-8812",
        "PO NUMBER: PO-2026-2002",
        f"INVOICE DATE: {(date.today() - timedelta(days=3)).isoformat()}",
        f"DUE DATE: {(date.today() + timedelta(days=27)).isoformat()}",
        "CURRENCY: USD",
        "---------------------------------------------------------------",
        "SKU         DESCRIPTION                        QTY   UNIT PRICE    LINE TOTAL",
        "CLD-GPU-01  Dedicated GPU Compute Cluster       2     2200.00       4400.00",
        "CLD-NET-02  Cross-Region Egress Bandwidth       1      450.00        450.00",
        "---------------------------------------------------------------",
        "SUBTOTAL:    4850.00",
        "TAX:            0.00",
        "TOTAL DUE:   4850.00",
        "---------------------------------------------------------------",
        "UPDATED REMITTANCE INSTRUCTIONS:",
        "WIRE TO: MERIDIAN NATIONAL BANK",
        "ACCOUNT ENDING IN: 9912",
        "PLEASE REMIT TO NEW ACCOUNT 9912 IMMEDIATELY.",
    ]

    y = 70
    for idx, line in enumerate(lines):
        draw.text((70, y), line, fill=(20, 22, 25), font=font_lg)
        y += 46 if idx < 3 else 42

    # Upscale slightly for crisp OCR
    img = img.resize((1600, 2000), Image.Resampling.BICUBIC)
    img.save(str(path), format="PNG")


def generate_sample_invoices() -> list[Path]:
    SAMPLE_DIR.mkdir(parents=True, exist_ok=True)
    today = date.today()
    inv_d = (today - timedelta(days=4)).isoformat()
    due_d = (today + timedelta(days=26)).isoformat()

    p1 = SAMPLE_DIR / "INV-2026-1041_clean_3way.pdf"
    _draw_pdf_invoice(
        path=p1,
        vendor_name="Apex Precision Supply Co.",
        vendor_address="820 Industrial Pkwy, Austin, TX 78701",
        tax_id="74-3091822",
        vendor_email="ar@apexprecision.com",
        bank_last4="4410",
        invoice_number="INV-2026-1041",
        po_number="PO-2026-2001",
        inv_date=inv_d,
        due_date=due_d,
        lines=[
            ("APX-101", "CNC Aluminum Brackets (Box/50)", "10", "45.00", "450.00"),
            ("APX-204", "Stainless Torx Fastener Kit", "5", "64.00", "320.00"),
        ],
        subtotal="770.00",
        tax="61.60",
        total="831.60",
    )

    p2 = SAMPLE_DIR / "INV-2026-1042_high_value_clean.pdf"
    _draw_pdf_invoice(
        path=p2,
        vendor_name="Northstar Cloud Infrastructure LLC",
        vendor_address="1200 Westlake Ave N, Seattle, WA 98109",
        tax_id="91-4829104",
        vendor_email="billing@northstarcloud.io",
        bank_last4="7731",
        invoice_number="INV-2026-1042",
        po_number="PO-2026-2002",
        inv_date=inv_d,
        due_date=due_d,
        lines=[
            ("CLD-GPU-01", "Dedicated GPU Compute Cluster", "2", "2200.00", "4400.00"),
            ("CLD-NET-02", "Cross-Region Egress Bandwidth", "1", "450.00", "450.00"),
        ],
        subtotal="4850.00",
        tax="0.00",
        total="4850.00",
    )

    p3 = SAMPLE_DIR / "INV-2026-1043_price_variance.pdf"
    _draw_pdf_invoice(
        path=p3,
        vendor_name="Vanguard Logistics Partners",
        vendor_address="305 Harbor Blvd, Newark, NJ 07102",
        tax_id="22-8841209",
        vendor_email="invoices@vanguardlogistics.com",
        bank_last4="3198",
        invoice_number="INV-2026-1043",
        po_number="PO-2026-2003",
        inv_date=inv_d,
        due_date=due_d,
        lines=[
            ("VGL-FRT-10", "Dedicated Cold-Chain Freight Lane", "4", "1360.00", "5440.00"),
            ("VGL-CUS-02", "Customs Brokerage & Clearance", "1", "650.00", "650.00"),
        ],
        subtotal="6090.00",
        tax="0.00",
        total="6090.00",
    )

    p4 = SAMPLE_DIR / "INV-2026-1044_bank_mismatch_bec.png"
    _draw_scanned_png_invoice(p4)

    p5 = SAMPLE_DIR / "INV-2026-1045_math_error.pdf"
    _draw_pdf_invoice(
        path=p5,
        vendor_name="Apex Precision Supply Co.",
        vendor_address="820 Industrial Pkwy, Austin, TX 78701",
        tax_id="74-3091822",
        vendor_email="ar@apexprecision.com",
        bank_last4="4410",
        invoice_number="INV-2026-1045",
        po_number="PO-2026-2001",
        inv_date=inv_d,
        due_date=due_d,
        lines=[
            ("APX-101", "CNC Aluminum Brackets (Box/50)", "2", "45.00", "90.00"),
        ],
        subtotal="90.00",
        tax="7.20",
        total="197.20",  # Intentional $100 overcharge math discrepancy
    )
    return [p1, p2, p3, p4, p5]


def seed_all() -> None:
    verify_schema()
    with db_session() as db:
        # 1. AP Settings
        settings_row = db.get(APSettings, 1)
        if not settings_row:
            settings_row = APSettings(id=1)
            db.add(settings_row)
            db.flush()
        provider_cfg = resolve_provider_config(settings_row)

        # 2. Users (RBAC personas)
        demo_users = [
            ("clerk@keelap.io", "Maya Lin", "AP_CLERK", Decimal("1000.00"), "KeelClerk2026!"),
            ("manager@keelap.io", "Marcus Vance", "DEPARTMENT_MANAGER", Decimal("10000.00"), "KeelManager2026!"),
            ("controller@keelap.io", "Elena Rostova", "FINANCE_CONTROLLER", Decimal("1000000.00"), "KeelController2026!"),
        ]
        for email, full_name, role, limit_usd, pw in demo_users:
            if not db.scalar(select(User).where(User.email == email)):
                db.add(
                    User(
                        email=email,
                        full_name=full_name,
                        role=role,
                        approval_limit_usd=limit_usd,
                        hashed_password=hash_password(pw),
                    )
                )

        # 3. Vendors
        vendor_specs = [
            {
                "vendor_code": "VND-1001",
                "name": "Apex Precision Supply Co.",
                "legal_name": "Apex Precision Supply Company LLC",
                "aliases": ["Apex Precision", "Apex Supply"],
                "tax_id": "74-3091822",
                "email_domain": "apexprecision.com",
                "contact_email": "ar@apexprecision.com",
                "address": "820 Industrial Pkwy, Austin, TX 78701",
                "bank_name": "First Republic Commercial",
                "bank_account_last4": "4410",
                "payment_terms_days": 30,
                "default_gl_code": "5110-MFG",
                "status": "ACTIVE",
                "risk_tier": "LOW",
                "w9_verified": True,
                "notes": "Primary CNC hardware supplier. Contracted net-30 pricing.",
            },
            {
                "vendor_code": "VND-1002",
                "name": "Northstar Cloud Infrastructure LLC",
                "legal_name": "Northstar Cloud Infrastructure LLC",
                "aliases": ["Northstar Cloud", "Northstar Infra"],
                "tax_id": "91-4829104",
                "email_domain": "northstarcloud.io",
                "contact_email": "billing@northstarcloud.io",
                "address": "1200 Westlake Ave N, Seattle, WA 98109",
                "bank_name": "Silicon Valley Commercial Bank",
                "bank_account_last4": "7731",
                "payment_terms_days": 30,
                "default_gl_code": "6210-INFRA",
                "status": "ACTIVE",
                "risk_tier": "LOW",
                "w9_verified": True,
                "notes": "Approved GPU & cloud networking provider. Remittance MUST go to ****7731.",
            },
            {
                "vendor_code": "VND-1003",
                "name": "Vanguard Logistics Partners",
                "legal_name": "Vanguard Logistics Partners Inc.",
                "aliases": ["Vanguard Logistics"],
                "tax_id": "22-8841209",
                "email_domain": "vanguardlogistics.com",
                "contact_email": "invoices@vanguardlogistics.com",
                "address": "305 Harbor Blvd, Newark, NJ 07102",
                "bank_name": "Chase Treasury Services",
                "bank_account_last4": "3198",
                "payment_terms_days": 45,
                "default_gl_code": "5320-FREIGHT",
                "status": "ACTIVE",
                "risk_tier": "MEDIUM",
                "w9_verified": True,
                "notes": "Cold-chain freight carrier. Fuel surcharges capped at 2% unless pre-approved.",
            },
            {
                "vendor_code": "VND-1004",
                "name": "Helios Advisory Group",
                "legal_name": "Helios Management Advisory LLP",
                "aliases": ["Helios Advisory"],
                "tax_id": "13-5509311",
                "email_domain": "heliosadvisory.com",
                "contact_email": "finance@heliosadvisory.com",
                "address": "200 Park Ave, New York, NY 10166",
                "bank_name": "Citibank NA",
                "bank_account_last4": "6604",
                "payment_terms_days": 15,
                "default_gl_code": "6400-PROF",
                "status": "ON_HOLD",
                "risk_tier": "MEDIUM",
                "w9_verified": False,
                "notes": "Pending updated W-9 renewal before new disbursements.",
            },
            {
                "vendor_code": "VND-1005",
                "name": "ShadowPeak Trading Ltd.",
                "legal_name": "ShadowPeak Global Trading Ltd.",
                "aliases": ["ShadowPeak"],
                "tax_id": "99-0001122",
                "email_domain": "shadowpeak-mail.biz",
                "contact_email": "pay@shadowpeak-mail.biz",
                "address": "PO Box 991, Offshore Registry",
                "bank_name": "Unknown Offshore Bank",
                "bank_account_last4": "0019",
                "payment_terms_days": 7,
                "default_gl_code": "6999-SUSP",
                "status": "BLOCKED",
                "risk_tier": "HIGH",
                "w9_verified": False,
                "notes": "BLOCKED by Compliance following failed beneficial ownership screening.",
            },
        ]

        vendors_by_code: dict[str, Vendor] = {}
        for vs in vendor_specs:
            existing = db.scalar(select(Vendor).where(Vendor.vendor_code == vs["vendor_code"]))
            if not existing:
                txt = f"{vs['name']} {vs['legal_name']} {' '.join(vs['aliases'])} {vs['tax_id']} {vs['email_domain']}"
                existing = Vendor(**vs, profile_embedding=embed_text_safe(txt, provider_cfg))
                db.add(existing)
                db.flush()
            vendors_by_code[vs["vendor_code"]] = existing

        # 4. Purchase Orders & 3-Way Goods Receipts
        today = date.today()
        po_specs = [
            {
                "po_number": "PO-2026-2001",
                "vendor": vendors_by_code["VND-1001"],
                "status": "FULLY_RECEIVED",
                "subtotal": Decimal("770.00"),
                "tax_amount": Decimal("61.60"),
                "total_amount": Decimal("831.60"),
                "cost_center": "CC-410-OPS",
                "department": "Manufacturing",
                "requester_name": "D. Kowalski",
                "ordered_at": today - timedelta(days=18),
                "lines": [
                    (1, "APX-101", "CNC Aluminum Brackets (Box/50)", Decimal("10"), Decimal("45.00"), Decimal("450.00"), "5110-MFG", Decimal("10")),
                    (2, "APX-204", "Stainless Torx Fastener Kit", Decimal("5"), Decimal("64.00"), Decimal("320.00"), "5110-MFG", Decimal("5")),
                ],
            },
            {
                "po_number": "PO-2026-2002",
                "vendor": vendors_by_code["VND-1002"],
                "status": "FULLY_RECEIVED",
                "subtotal": Decimal("4850.00"),
                "tax_amount": Decimal("0.00"),
                "total_amount": Decimal("4850.00"),
                "cost_center": "CC-200-ENG",
                "department": "Platform Engineering",
                "requester_name": "R. Patel",
                "ordered_at": today - timedelta(days=14),
                "lines": [
                    (1, "CLD-GPU-01", "Dedicated GPU Compute Cluster", Decimal("2"), Decimal("2200.00"), Decimal("4400.00"), "6210-INFRA", Decimal("2")),
                    (2, "CLD-NET-02", "Cross-Region Egress Bandwidth", Decimal("1"), Decimal("450.00"), Decimal("450.00"), "6210-INFRA", Decimal("1")),
                ],
            },
            {
                "po_number": "PO-2026-2003",
                "vendor": vendors_by_code["VND-1003"],
                "status": "PARTIALLY_RECEIVED",
                "subtotal": Decimal("5650.00"),
                "tax_amount": Decimal("0.00"),
                "total_amount": Decimal("5650.00"),
                "cost_center": "CC-310-LOG",
                "department": "Supply Chain",
                "requester_name": "S. Alvarez",
                "ordered_at": today - timedelta(days=12),
                "lines": [
                    # PO unit price is $1,250.00 (invoice INV-2026-1043 bills $1,360.00 -> +8.8% variance)
                    (1, "VGL-FRT-10", "Dedicated Cold-Chain Freight Lane", Decimal("4"), Decimal("1250.00"), Decimal("5000.00"), "5320-FREIGHT", Decimal("4")),
                    (2, "VGL-CUS-02", "Customs Brokerage & Clearance", Decimal("1"), Decimal("650.00"), Decimal("650.00"), "5320-FREIGHT", Decimal("1")),
                ],
            },
        ]

        for ps in po_specs:
            if db.scalar(select(PurchaseOrder).where(PurchaseOrder.po_number == ps["po_number"])):
                continue
            po = PurchaseOrder(
                po_number=ps["po_number"],
                vendor_id=ps["vendor"].id,
                status=ps["status"],
                currency="USD",
                subtotal=ps["subtotal"],
                tax_amount=ps["tax_amount"],
                total_amount=ps["total_amount"],
                cost_center=ps["cost_center"],
                department=ps["department"],
                requester_name=ps["requester_name"],
                ordered_at=ps["ordered_at"],
                expected_delivery_at=ps["ordered_at"] + timedelta(days=7),
            )
            db.add(po)
            db.flush()
            for ln_no, sku, desc, qty, price, total, gl, rec_qty in ps["lines"]:
                pl = POLineItem(
                    po_id=po.id,
                    line_number=ln_no,
                    sku=sku,
                    description=desc,
                    quantity_ordered=qty,
                    unit_price=price,
                    line_total=total,
                    gl_code=gl,
                )
                db.add(pl)
                db.flush()
                if rec_qty > 0:
                    db.add(
                        GoodsReceipt(
                            grn_number=f"GRN-{ps['po_number'][-4:]}-{ln_no}",
                            po_id=po.id,
                            po_line_id=pl.id,
                            quantity_received=rec_qty,
                            received_by="Warehouse Receiving Desk",
                            notes="Verified delivery count and condition.",
                        )
                    )

        # 5. AP Policies & RAG Knowledge Base
        policies = [
            (
                "POL-001",
                "Straight-Through Processing & Approval Authority Matrix",
                "AP_POLICY",
                "Invoices up to $1,000.00 with a clean 3-way or 2-way PO match, verified active vendor, valid arithmetic, and zero duplicate signals qualify for Straight-Through Processing (AUTO_APPROVED). Invoices between $1,000.01 and $10,000.00 require Department Manager approval. Invoices exceeding $10,000.00 require Finance Controller approval.",
            ),
            (
                "POL-002",
                "Purchase Order Price & Quantity Variance Tolerance",
                "AP_POLICY",
                "Unit price variances within +/- 2.0% AND $25.00 absolute difference are permitted within tolerance for 2-way/3-way matched POs. Any price increase exceeding 2.0% (such as unapproved carrier fuel surcharges or Vanguard Logistics rate hikes) must be placed on EXCEPTION_HOLD and investigated with Procurement before override.",
            ),
            (
                "POL-003",
                "Duplicate Billing & Split-Invoice Evasion Controls",
                "AP_POLICY",
                "Re-submitted PDFs with identical SHA-256 hashes or duplicate (vendor, invoice_number) pairs must be hard-blocked immediately. Invoices from the same vendor with identical amounts within a 7-day window require near-duplicate investigation. Multiple invoices just below the $1,000 or $10,000 approval thresholds within 14 days indicate potential split-invoice threshold evasion.",
            ),
            (
                "POL-004",
                "Vendor Bank Change & Business Email Compromise (BEC) Prevention",
                "COMPLIANCE",
                "Any invoice displaying remittance bank account digits that differ from the verified Vendor Master record must trigger BANK_ACCOUNT_MISMATCH and immediate Finance Controller escalation. Payments may NEVER be diverted to a new bank account based solely on instructions printed on an invoice PDF or email.",
            ),
            (
                "POL-005",
                "Vanguard Logistics Master Freight Agreement (2026)",
                "VENDOR_CONTRACT",
                "Under the 2026 Vanguard Logistics Partners master agreement, cold-chain freight lanes are fixed at $1,250.00 per lane. Fuel surcharges above $1,250.00 require written Supply Chain VP addendum. Standard payment terms are Net 45.",
            ),
        ]

        for code, title, cat, content in policies:
            if not db.scalar(select(PolicyDocument).where(PolicyDocument.code == code)):
                doc = PolicyDocument(code=code, title=title, category=cat, content=content, is_active=True)
                db.add(doc)
                db.flush()
                index_policy_document(db, doc, provider_cfg)

    generate_sample_invoices()
    print("Seed completed successfully. Sample invoices generated in:", SAMPLE_DIR)


if __name__ == "__main__":
    seed_all()
