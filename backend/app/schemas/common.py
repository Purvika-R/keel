from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal
import uuid

from pydantic import BaseModel, ConfigDict, Field


class ORMModel(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class LoginRequest(BaseModel):
    email: str
    password: str


class UserOut(ORMModel):
    id: uuid.UUID
    email: str
    full_name: str
    role: str
    approval_limit_usd: Decimal
    is_active: bool


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class VendorCreate(BaseModel):
    vendor_code: str
    name: str
    legal_name: str | None = None
    aliases: list[str] = Field(default_factory=list)
    tax_id: str | None = None
    email_domain: str | None = None
    contact_email: str | None = None
    address: str | None = None
    bank_name: str | None = None
    bank_account_last4: str | None = None
    payment_terms_days: int = 30
    default_currency: str = "USD"
    default_gl_code: str | None = None
    status: str = "ACTIVE"
    risk_tier: str = "LOW"
    w9_verified: bool = True
    notes: str | None = None


class VendorOut(ORMModel):
    id: uuid.UUID
    vendor_code: str
    name: str
    legal_name: str | None
    aliases: list[str]
    tax_id: str | None
    email_domain: str | None
    contact_email: str | None
    address: str | None
    bank_name: str | None
    bank_account_last4: str | None
    payment_terms_days: int
    default_currency: str
    default_gl_code: str | None
    status: str
    risk_tier: str
    w9_verified: bool
    notes: str | None
    created_at: datetime


class POLineOut(ORMModel):
    id: uuid.UUID
    line_number: int
    sku: str | None
    description: str
    quantity_ordered: Decimal
    unit_price: Decimal
    line_total: Decimal
    gl_code: str | None


class GoodsReceiptOut(ORMModel):
    id: uuid.UUID
    grn_number: str
    po_line_id: uuid.UUID
    quantity_received: Decimal
    received_by: str
    received_at: datetime
    notes: str | None


class POLineCreate(BaseModel):
    sku: str | None = None
    description: str
    quantity_ordered: Decimal
    unit_price: Decimal
    gl_code: str | None = None


class PurchaseOrderCreate(BaseModel):
    po_number: str
    vendor_id: uuid.UUID
    currency: str = "USD"
    tax_amount: Decimal = Decimal("0.00")
    cost_center: str | None = None
    department: str | None = None
    requester_name: str | None = None
    ordered_at: date | None = None
    expected_delivery_at: date | None = None
    notes: str | None = None
    line_items: list[POLineCreate] = Field(min_length=1)


class GoodsReceiptCreate(BaseModel):
    grn_number: str | None = None
    po_line_id: uuid.UUID
    quantity_received: Decimal
    received_by: str | None = None
    notes: str | None = None


class PurchaseOrderOut(ORMModel):
    id: uuid.UUID
    po_number: str
    vendor_id: uuid.UUID
    vendor_name: str | None = None
    status: str
    currency: str
    subtotal: Decimal
    tax_amount: Decimal
    total_amount: Decimal
    cost_center: str | None
    department: str | None
    requester_name: str | None
    ordered_at: date
    expected_delivery_at: date | None
    notes: str | None
    line_items: list[POLineOut] = Field(default_factory=list)
    goods_receipts: list[GoodsReceiptOut] = Field(default_factory=list)


class InvoiceLineOut(ORMModel):
    id: uuid.UUID
    line_number: int
    sku: str | None
    description: str
    quantity: Decimal | None
    unit_price: Decimal | None
    line_total: Decimal | None
    matched_po_line_id: uuid.UUID | None
    gl_code: str | None
    variance_amount: Decimal | None
    variance_pct: float | None
    match_status: str


class ApprovalDecisionOut(ORMModel):
    id: uuid.UUID
    decision: str
    decided_by_label: str
    is_automated: bool
    rules_triggered: list[Any]
    rationale: str
    created_at: datetime


class AgentTraceOut(ORMModel):
    id: uuid.UUID
    run_id: str
    step_order: int
    node_name: str
    status: str
    summary: str
    tool_calls: list[Any]
    rag_citations: list[Any]
    output_snapshot: dict[str, Any]
    duration_ms: int
    created_at: datetime


class InvoiceSummaryOut(ORMModel):
    id: uuid.UUID
    file_name: str
    mime_type: str
    status: str
    vendor_id: uuid.UUID | None
    matched_po_id: uuid.UUID | None
    extracted_vendor_name: str | None
    extracted_po_number: str | None
    invoice_number: str | None
    invoice_date: date | None
    due_date: date | None
    currency: str
    total_amount: Decimal | None
    ocr_confidence: float | None
    extraction_confidence: float | None
    risk_score: int
    exception_codes: list[str]
    assigned_approver_role: str | None
    requires_human_review: bool
    created_at: datetime


class InvoiceDetailOut(InvoiceSummaryOut):
    file_sha256: str
    subtotal: Decimal | None
    tax_amount: Decimal | None
    shipping_amount: Decimal | None
    discount_amount: Decimal | None
    ocr_text: str | None
    ocr_engine: str | None
    extracted_payload: dict[str, Any]
    vendor_verification: dict[str, Any]
    validation_results: dict[str, Any]
    match_results: dict[str, Any]
    duplicate_check: dict[str, Any]
    ai_investigation_memo: dict[str, Any]
    approved_at: datetime | None
    paid_at: datetime | None
    line_items: list[InvoiceLineOut] = Field(default_factory=list)
    approval_decisions: list[ApprovalDecisionOut] = Field(default_factory=list)
    agent_traces: list[AgentTraceOut] = Field(default_factory=list)


class DecisionRequest(BaseModel):
    decision: Literal["APPROVED", "OVERRIDE_APPROVED", "REJECTED", "VENDOR_CLARIFICATION", "HOLD"] = Field(description="Supported human approval decision")
    rationale: str


class InvoicePatchRequest(BaseModel):
    vendor_id: uuid.UUID | None = None
    extracted_po_number: str | None = None
    invoice_number: str | None = None


class PaymentBatchCreate(BaseModel):
    invoice_ids: list[uuid.UUID]
    payment_method: str = "ACH"
    scheduled_date: date
    notes: str | None = None


class PaymentConfirmRequest(BaseModel):
    external_payment_ref: str


class PaymentBatchCancelRequest(BaseModel):
    reason: str


class PaymentItemOut(ORMModel):
    id: uuid.UUID
    invoice_id: uuid.UUID
    vendor_id: uuid.UUID
    invoice_number: str | None = None
    vendor_name: str | None = None
    vendor_bank_last4: str | None = None
    amount: Decimal
    status: str
    remittance_note: str | None


class PaymentBatchOut(ORMModel):
    id: uuid.UUID
    batch_number: str
    status: str
    currency: str
    total_amount: Decimal
    invoice_count: int
    payment_method: str
    scheduled_date: date
    external_payment_ref: str | None
    notes: str | None
    created_by_label: str
    confirmed_by_label: str | None
    confirmed_at: datetime | None
    created_at: datetime
    items: list[PaymentItemOut] = Field(default_factory=list)


class PolicyCreate(BaseModel):
    code: str
    title: str
    category: str = "AP_POLICY"
    content: str
    is_active: bool = True


class PolicyOut(ORMModel):
    id: uuid.UUID
    code: str
    title: str
    category: str
    content: str
    is_active: bool
    created_at: datetime


class APSettingsUpdate(BaseModel):
    llm_provider: str
    llm_model: str
    llm_base_url: str
    embedding_provider: str
    embedding_model: str
    auto_approve_limit: Decimal
    manager_approve_limit: Decimal
    price_variance_pct_tolerance: Decimal
    amount_variance_abs_tolerance: Decimal
    near_dup_days_window: int
    min_ocr_confidence: Decimal


class APSettingsOut(APSettingsUpdate, ORMModel):
    id: int
    updated_at: datetime


class AuditLogOut(ORMModel):
    id: uuid.UUID
    actor_type: str
    actor_id: str
    action: str
    entity_type: str
    entity_id: str
    before_state: dict[str, Any] | None
    after_state: dict[str, Any] | None
    reason: str | None
    trace_id: str | None
    created_at: datetime
