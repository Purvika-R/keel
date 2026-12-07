from datetime import date, datetime, timezone
from decimal import Decimal
import uuid

from pgvector.sqlalchemy import Vector
from sqlalchemy import Boolean, Date, DateTime, Float, ForeignKey, Integer, Numeric, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Invoice(Base):
    """Central Accounts Payable invoice ledger."""

    __tablename__ = "invoices"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    file_name: Mapped[str] = mapped_column(String(255), nullable=False)
    file_path: Mapped[str] = mapped_column(String(512), nullable=False)
    file_sha256: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    mime_type: Mapped[str] = mapped_column(String(128), nullable=False)

    status: Mapped[str] = mapped_column(String(40), nullable=False, default="UPLOADED", index=True)
    vendor_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("vendors.id"), index=True)
    matched_po_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("purchase_orders.id"), index=True)

    extracted_vendor_name: Mapped[str | None] = mapped_column(String(255))
    extracted_po_number: Mapped[str | None] = mapped_column(String(64))
    invoice_number: Mapped[str | None] = mapped_column(String(128), index=True)
    normalized_invoice_number: Mapped[str | None] = mapped_column(String(128), index=True)
    invoice_date: Mapped[date | None] = mapped_column(Date)
    due_date: Mapped[date | None] = mapped_column(Date)
    currency: Mapped[str] = mapped_column(String(8), nullable=False, default="USD")

    subtotal: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    tax_amount: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    shipping_amount: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    discount_amount: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    total_amount: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))

    ocr_text: Mapped[str | None] = mapped_column(Text)
    ocr_engine: Mapped[str | None] = mapped_column(String(64))
    ocr_confidence: Mapped[float | None] = mapped_column(Float)
    extraction_confidence: Mapped[float | None] = mapped_column(Float)

    extracted_payload: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    vendor_verification: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    validation_results: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    match_results: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    duplicate_check: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)
    ai_investigation_memo: Mapped[dict] = mapped_column(JSONB, default=dict, nullable=False)

    risk_score: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    exception_codes: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    assigned_approver_role: Mapped[str | None] = mapped_column(String(50))
    requires_human_review: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    content_embedding: Mapped[list[float] | None] = mapped_column(Vector(768))

    uploaded_by_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    paid_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    vendor = relationship("Vendor", back_populates="invoices")
    matched_po = relationship("PurchaseOrder")
    line_items = relationship("InvoiceLineItem", back_populates="invoice", cascade="all, delete-orphan", order_by="InvoiceLineItem.line_number")
    approval_decisions = relationship("ApprovalDecision", back_populates="invoice", cascade="all, delete-orphan", order_by="ApprovalDecision.created_at.desc()")
    agent_traces = relationship("AgentTrace", back_populates="invoice", cascade="all, delete-orphan", order_by="AgentTrace.created_at.asc(), AgentTrace.step_order.asc()")


class InvoiceLineItem(Base):
    """Extracted and matched invoice line item."""

    __tablename__ = "invoice_line_items"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    invoice_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False, index=True)
    line_number: Mapped[int] = mapped_column(Integer, nullable=False)
    sku: Mapped[str | None] = mapped_column(String(64))
    description: Mapped[str] = mapped_column(Text, nullable=False)
    quantity: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    unit_price: Mapped[Decimal | None] = mapped_column(Numeric(14, 4))
    line_total: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    matched_po_line_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("po_line_items.id"))
    gl_code: Mapped[str | None] = mapped_column(String(32))
    variance_amount: Mapped[Decimal | None] = mapped_column(Numeric(14, 2))
    variance_pct: Mapped[float | None] = mapped_column(Float)
    match_status: Mapped[str] = mapped_column(String(32), nullable=False, default="UNMATCHED")

    invoice = relationship("Invoice", back_populates="line_items")


class ApprovalDecision(Base):
    """Human-in-the-loop and automated policy decisions."""

    __tablename__ = "approval_decisions"

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    invoice_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False, index=True)
    decision: Mapped[str] = mapped_column(String(40), nullable=False)
    decided_by_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    decided_by_label: Mapped[str] = mapped_column(String(128), nullable=False)
    is_automated: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    rules_triggered: Mapped[list] = mapped_column(JSONB, default=list, nullable=False)
    rationale: Mapped[str] = mapped_column(Text, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, nullable=False)

    invoice = relationship("Invoice", back_populates="approval_decisions")
