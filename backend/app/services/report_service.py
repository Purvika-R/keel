from datetime import date, datetime
from decimal import Decimal
import io
from typing import Iterable

from reportlab.lib import colors
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from sqlalchemy import desc, select
from sqlalchemy.orm import Session, selectinload

from app.models.audit import AuditLog
from app.models.invoice import Invoice
from app.models.payment import PaymentBatch


NAVY = colors.HexColor("#0F2942")
SLATE = colors.HexColor("#575E68")
RULE = colors.HexColor("#DFDAD0")
CANVAS = colors.HexColor("#F6F4EF")
EMERALD = colors.HexColor("#0E6245")
CRIMSON = colors.HexColor("#A61B29")


def _fmt_money(val: Decimal | float | None, currency: str = "USD") -> str:
    if val is None:
        return "—"
    return f"{currency} {Decimal(str(val)):,.2f}"


def _styled_table(data: list[list], col_widths: list[float] | None = None) -> Table:
    t = Table(data, colWidths=col_widths, repeatRows=1)
    t.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), NAVY),
                ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, 0), 8),
                ("FONTNAME", (0, 1), (-1, -1), "Helvetica"),
                ("FONTSIZE", (0, 1), (-1, -1), 7.5),
                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, CANVAS]),
                ("GRID", (0, 0), (-1, -1), 0.4, RULE),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("LEFTPADDING", (0, 0), (-1, -1), 5),
                ("RIGHTPADDING", (0, 0), (-1, -1), 5),
                ("TOPPADDING", (0, 0), (-1, -1), 4),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
            ]
        )
    )
    return t


def generate_audit_compliance_pdf(
    db: Session,
    date_from: date | None = None,
    date_to: date | None = None,
) -> bytes:
    """Build a multi-section AP Audit & Compliance PDF package from PostgreSQL records."""
    inv_q = select(Invoice).options(selectinload(Invoice.vendor), selectinload(Invoice.approval_decisions)).order_by(desc(Invoice.created_at))
    if date_from:
        inv_q = inv_q.where(Invoice.created_at >= datetime.combine(date_from, datetime.min.time()))
    if date_to:
        inv_q = inv_q.where(Invoice.created_at <= datetime.combine(date_to, datetime.max.time()))
    invoices = db.scalars(inv_q).all()

    batches = db.scalars(select(PaymentBatch).order_by(desc(PaymentBatch.created_at))).all()

    log_q = select(AuditLog).order_by(desc(AuditLog.created_at)).limit(80)
    if date_from:
        log_q = log_q.where(AuditLog.created_at >= datetime.combine(date_from, datetime.min.time()))
    if date_to:
        log_q = log_q.where(AuditLog.created_at <= datetime.combine(date_to, datetime.max.time()))
    audit_logs = db.scalars(log_q).all()

    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=LETTER,
        leftMargin=0.55 * inch,
        rightMargin=0.55 * inch,
        topMargin=0.55 * inch,
        bottomMargin=0.55 * inch,
        title="Keel AP Audit & Compliance Report",
    )
    styles = getSampleStyleSheet()
    h1 = ParagraphStyle("KeelH1", parent=styles["Heading1"], fontName="Helvetica-Bold", fontSize=16, textColor=NAVY, spaceAfter=4)
    h2 = ParagraphStyle("KeelH2", parent=styles["Heading2"], fontName="Helvetica-Bold", fontSize=11, textColor=NAVY, spaceBefore=12, spaceAfter=6)
    meta = ParagraphStyle("KeelMeta", parent=styles["Normal"], fontSize=8.5, textColor=SLATE, spaceAfter=10)
    body = ParagraphStyle("KeelBody", parent=styles["Normal"], fontSize=8, textColor=colors.black)

    story: list = []
    period_label = f"{date_from.isoformat() if date_from else 'Inception'} to {date_to.isoformat() if date_to else 'Present'}"
    story.append(Paragraph("KEEL AP — AUDIT & COMPLIANCE REPORT", h1))
    story.append(
        Paragraph(
            f"Reporting Period: {period_label} &nbsp;|&nbsp; Generated: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}",
            meta,
        )
    )

    # 1. KPI Summary
    total_vol = sum((i.total_amount or Decimal("0.00")) for i in invoices if i.status != "REJECTED")
    settled = sum((i.total_amount or Decimal("0.00")) for i in invoices if i.status == "PAID")
    open_exc = sum(1 for i in invoices if i.status in {"EXCEPTION_HOLD", "PENDING_APPROVAL", "VENDOR_CLARIFICATION"})
    auto_cnt = sum(1 for i in invoices if i.status == "AUTO_APPROVED" or any(d.is_automated for d in i.approval_decisions))
    stp_pct = round((auto_cnt / len(invoices)) * 100, 1) if invoices else 0.0

    story.append(Paragraph("1. Executive Financial Controls Summary", h2))
    kpi_rows = [
        ["Metric", "Value", "Metric", "Value"],
        ["Total Invoices Evaluated", str(len(invoices)), "Total Non-Rejected Volume", _fmt_money(total_vol)],
        ["Settled / Paid Spend", _fmt_money(settled), "Straight-Through Rate (STP)", f"{stp_pct}%"],
        ["Open Exceptions / Approvals", str(open_exc), "Payment Batches Recorded", str(len(batches))],
    ]
    story.append(_styled_table(kpi_rows, [1.85 * inch, 1.65 * inch, 2.0 * inch, 1.9 * inch]))
    story.append(Spacer(1, 8))

    # 2. Invoice Ledger Register
    story.append(Paragraph("2. Invoice Subledger & Exception Register", h2))
    inv_rows: list[list] = [["Invoice #", "Vendor", "PO Ref", "Total", "Risk", "Status", "Exceptions"]]
    for inv in invoices[:45]:
        v_name = inv.vendor.name if inv.vendor else (inv.extracted_vendor_name or "Unmatched")
        inv_rows.append([
            Paragraph(inv.invoice_number or inv.file_name[:20], body),
            Paragraph(v_name[:28], body),
            inv.extracted_po_number or "—",
            _fmt_money(inv.total_amount, inv.currency),
            str(inv.risk_score),
            inv.status,
            Paragraph(", ".join(inv.exception_codes or []) or "None", body),
        ])
    if len(inv_rows) == 1:
        inv_rows.append(["No invoices in selected period", "—", "—", "—", "—", "—", "—"])
    story.append(_styled_table(inv_rows, [1.1 * inch, 1.45 * inch, 0.85 * inch, 0.95 * inch, 0.45 * inch, 1.1 * inch, 1.5 * inch]))

    # 3. Payment Batches Register
    story.append(Paragraph("3. Treasury Payment Batch Settlement Register", h2))
    pay_rows: list[list] = [["Batch #", "Method", "Value Date", "Invoices", "Total", "Status", "Bank Settlement Ref"]]
    for b in batches[:30]:
        pay_rows.append([
            b.batch_number,
            b.payment_method,
            b.scheduled_date.isoformat(),
            str(b.invoice_count),
            _fmt_money(b.total_amount, b.currency),
            b.status,
            b.external_payment_ref or "Pending Confirmation",
        ])
    if len(pay_rows) == 1:
        pay_rows.append(["No payment batches recorded", "—", "—", "—", "—", "—", "—"])
    story.append(_styled_table(pay_rows, [1.35 * inch, 0.65 * inch, 0.85 * inch, 0.6 * inch, 1.0 * inch, 1.25 * inch, 1.7 * inch]))

    # 4. Immutable Audit Trail Sample
    story.append(Paragraph("4. Immutable Compliance Audit Trail (Latest Events)", h2))
    log_rows: list[list] = [["Timestamp (UTC)", "Actor", "Action", "Entity", "Reason / Detail"]]
    for lg in audit_logs[:40]:
        log_rows.append([
            lg.created_at.strftime("%Y-%m-%d %H:%M"),
            Paragraph(f"[{lg.actor_type}] {lg.actor_id}", body),
            Paragraph(lg.action, body),
            f"{lg.entity_type}:{lg.entity_id[:8]}",
            Paragraph((lg.reason or "—")[:120], body),
        ])
    if len(log_rows) == 1:
        log_rows.append(["—", "—", "No audit events", "—", "—"])
    story.append(_styled_table(log_rows, [1.05 * inch, 1.45 * inch, 1.45 * inch, 1.05 * inch, 2.4 * inch]))

    doc.build(story)
    return buf.getvalue()


def generate_invoice_audit_dossier_pdf(db: Session, invoice: Invoice) -> bytes:
    """Generate a single-invoice forensic audit dossier PDF with LangGraph traces & HITL sign-offs."""
    buf = io.BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=LETTER,
        leftMargin=0.55 * inch,
        rightMargin=0.55 * inch,
        topMargin=0.55 * inch,
        bottomMargin=0.55 * inch,
        title=f"Keel AP Audit Dossier - {invoice.invoice_number or invoice.id}",
    )
    styles = getSampleStyleSheet()
    h1 = ParagraphStyle("DossierH1", parent=styles["Heading1"], fontName="Helvetica-Bold", fontSize=15, textColor=NAVY, spaceAfter=4)
    h2 = ParagraphStyle("DossierH2", parent=styles["Heading2"], fontName="Helvetica-Bold", fontSize=10.5, textColor=NAVY, spaceBefore=10, spaceAfter=5)
    meta = ParagraphStyle("DossierMeta", parent=styles["Normal"], fontSize=8.5, textColor=SLATE, spaceAfter=8)
    body = ParagraphStyle("DossierBody", parent=styles["Normal"], fontSize=8, leading=11)

    story: list = []
    story.append(Paragraph(f"INVOICE AUDIT DOSSIER: {invoice.invoice_number or invoice.file_name}", h1))
    story.append(
        Paragraph(
            f"Invoice UUID: {invoice.id} &nbsp;|&nbsp; SHA-256: {invoice.file_sha256[:16]}... &nbsp;|&nbsp; Status: {invoice.status}",
            meta,
        )
    )

    v_name = invoice.vendor.name if invoice.vendor else (invoice.extracted_vendor_name or "Unmatched")
    summary_rows = [
        ["Field", "Value", "Field", "Value"],
        ["Vendor", Paragraph(v_name, body), "PO Reference", invoice.extracted_po_number or "None"],
        ["Invoice Date", str(invoice.invoice_date or "—"), "Due Date", str(invoice.due_date or "—")],
        ["Subtotal / Tax", f"{_fmt_money(invoice.subtotal, invoice.currency)} / {_fmt_money(invoice.tax_amount, invoice.currency)}", "Total Amount", _fmt_money(invoice.total_amount, invoice.currency)],
        ["OCR Engine / Conf", f"{invoice.ocr_engine or '—'} ({round((invoice.ocr_confidence or 0)*100)}%)", "Risk Score", f"{invoice.risk_score}/100"],
        ["Exception Codes", Paragraph(", ".join(invoice.exception_codes or []) or "None", body), "Required Approver", invoice.assigned_approver_role or "Auto / None"],
    ]
    story.append(_styled_table(summary_rows, [1.2 * inch, 2.45 * inch, 1.3 * inch, 2.45 * inch]))

    # Line items
    if invoice.line_items:
        story.append(Paragraph("Extracted Line Items & 3-Way PO Matching", h2))
        ln_rows: list[list] = [["#", "SKU", "Description", "Qty", "Unit Price", "Line Total", "Match Status"]]
        for ln in invoice.line_items:
            ln_rows.append([
                str(ln.line_number),
                ln.sku or "—",
                Paragraph(ln.description[:60], body),
                str(ln.quantity or "—"),
                _fmt_money(ln.unit_price, invoice.currency),
                _fmt_money(ln.line_total, invoice.currency),
                ln.match_status,
            ])
        story.append(_styled_table(ln_rows, [0.35 * inch, 0.85 * inch, 2.55 * inch, 0.55 * inch, 0.9 * inch, 0.95 * inch, 1.25 * inch]))

    # Investigation Memo
    memo = invoice.ai_investigation_memo or {}
    if memo.get("executive_summary"):
        story.append(Paragraph("AI Investigation Agent Memo", h2))
        story.append(Paragraph(f"<b>Recommendation:</b> {memo.get('recommended_action', 'N/A')}", body))
        story.append(Paragraph(memo["executive_summary"], body))
        if memo.get("cited_policies"):
            story.append(Paragraph(f"<b>Cited Policies:</b> {', '.join(memo['cited_policies'])}", body))

    # Approval Decisions
    if invoice.approval_decisions:
        story.append(Paragraph("Approval & Override Decisions", h2))
        dec_rows: list[list] = [["Timestamp", "Decision", "Decided By", "Rationale"]]
        for d in invoice.approval_decisions:
            dec_rows.append([
                d.created_at.strftime("%Y-%m-%d %H:%M"),
                d.decision,
                Paragraph(d.decided_by_label, body),
                Paragraph(d.rationale, body),
            ])
        story.append(_styled_table(dec_rows, [1.15 * inch, 1.25 * inch, 1.75 * inch, 3.25 * inch]))

    # LangGraph Execution Trace
    if invoice.agent_traces:
        story.append(Paragraph("LangGraph Execution Trace", h2))
        tr_rows: list[list] = [["Step", "Node", "Status", "Duration", "Summary"]]
        for tr in invoice.agent_traces:
            tr_rows.append([
                str(tr.step_order),
                tr.node_name,
                tr.status,
                f"{tr.duration_ms}ms",
                Paragraph(tr.summary[:180], body),
            ])
        story.append(_styled_table(tr_rows, [0.45 * inch, 1.4 * inch, 0.8 * inch, 0.65 * inch, 4.1 * inch]))

    doc.build(story)
    return buf.getvalue()
