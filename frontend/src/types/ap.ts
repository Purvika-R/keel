export interface User {
  id: string;
  email: string;
  full_name: string;
  role: "AP_CLERK" | "DEPARTMENT_MANAGER" | "FINANCE_CONTROLLER" | "ADMIN";
  approval_limit_usd: string;
  is_active: boolean;
}

export interface PersonaSummary {
  email: string;
  full_name: string;
  role: string;
  approval_limit_usd: string;
}

export interface Vendor {
  id: string;
  vendor_code: string;
  name: string;
  legal_name: string | null;
  aliases: string[];
  tax_id: string | null;
  email_domain: string | null;
  contact_email: string | null;
  address: string | null;
  bank_name: string | null;
  bank_account_last4: string | null;
  payment_terms_days: number;
  default_currency: string;
  default_gl_code: string | null;
  status: string;
  risk_tier: string;
  w9_verified: boolean;
  notes: string | null;
  created_at: string;
}

export interface POLine {
  id: string;
  line_number: number;
  sku: string | null;
  description: string;
  quantity_ordered: string;
  unit_price: string;
  line_total: string;
  gl_code: string | null;
}

export interface GoodsReceipt {
  id: string;
  grn_number: string;
  po_line_id: string;
  quantity_received: string;
  received_by: string;
  received_at: string;
  notes: string | null;
}

export interface PurchaseOrder {
  id: string;
  po_number: string;
  vendor_id: string;
  vendor_name?: string | null;
  status: string;
  currency: string;
  subtotal: string;
  tax_amount: string;
  total_amount: string;
  cost_center: string | null;
  department: string | null;
  requester_name: string | null;
  ordered_at: string;
  expected_delivery_at: string | null;
  notes: string | null;
  line_items: POLine[];
  goods_receipts: GoodsReceipt[];
}

export interface InvoiceLine {
  id: string;
  line_number: number;
  sku: string | null;
  description: string;
  quantity: string | null;
  unit_price: string | null;
  line_total: string | null;
  matched_po_line_id: string | null;
  gl_code: string | null;
  variance_amount: string | null;
  variance_pct: number | null;
  match_status: string;
}

export interface ApprovalDecision {
  id: string;
  decision: string;
  decided_by_label: string;
  is_automated: boolean;
  rules_triggered: Array<{ rule_id?: string; severity?: string; message?: string } | string>;
  rationale: string;
  created_at: string;
}

export interface AgentTrace {
  id: string;
  run_id: string;
  step_order: number;
  node_name: string;
  status: string;
  summary: string;
  tool_calls: Array<{ tool: string; args: Record<string, unknown>; result_preview: string }>;
  rag_citations: Array<{ policy_code: string; title: string; category: string; chunk_text: string; similarity: number }>;
  output_snapshot: Record<string, unknown>;
  duration_ms: number;
  created_at: string;
}

export interface InvoiceSummary {
  id: string;
  file_name: string;
  mime_type: string;
  status: string;
  vendor_id: string | null;
  matched_po_id: string | null;
  extracted_vendor_name: string | null;
  extracted_po_number: string | null;
  invoice_number: string | null;
  invoice_date: string | null;
  due_date: string | null;
  currency: string;
  total_amount: string | null;
  ocr_confidence: number | null;
  extraction_confidence: number | null;
  risk_score: number;
  exception_codes: string[];
  assigned_approver_role: string | null;
  requires_human_review: boolean;
  created_at: string;
}

export interface InvoiceDetail extends InvoiceSummary {
  file_sha256: string;
  subtotal: string | null;
  tax_amount: string | null;
  shipping_amount: string | null;
  discount_amount: string | null;
  ocr_text: string | null;
  ocr_engine: string | null;
  extracted_payload: Record<string, unknown>;
  vendor_verification: {
    matched?: boolean;
    vendor_code?: string;
    vendor_name?: string;
    match_method?: string;
    match_confidence?: number;
    checks?: Array<{ check: string; status: string; detail: string }>;
  };
  validation_results: {
    math_valid?: boolean;
    computed_lines_sum?: string;
    reconciled_total?: string | null;
    errors?: Array<{ code: string; message: string }>;
    warnings?: Array<{ code: string; message: string }>;
  };
  match_results: {
    match_status?: string;
    po_number?: string | null;
    has_goods_receipts?: boolean;
    summary?: string;
    line_matches?: Array<{
      line_number: number;
      match_status: string;
      variance_amount: number | null;
      variance_pct: number | null;
      po_qty?: number;
      received_qty?: number;
      prior_billed_qty?: number;
      detail: string;
    }>;
  };
  duplicate_check: {
    is_duplicate?: boolean;
    suspected_near_duplicate?: boolean;
    findings?: Array<{ layer: string; severity: string; matched_invoice_number?: string; detail: string }>;
  };
  ai_investigation_memo: {
    executive_summary?: string;
    key_findings?: string[];
    cited_policies?: string[];
    recommended_action?: string;
    confidence?: number;
    tools_invoked?: string[];
  };
  approved_at: string | null;
  paid_at: string | null;
  line_items: InvoiceLine[];
  approval_decisions: ApprovalDecision[];
  agent_traces: AgentTrace[];
}

export interface PaymentItem {
  id: string;
  invoice_id: string;
  vendor_id: string;
  invoice_number?: string | null;
  vendor_name?: string | null;
  vendor_bank_last4?: string | null;
  amount: string;
  status: string;
  remittance_note: string | null;
}

export interface PaymentBatch {
  id: string;
  batch_number: string;
  status: string;
  currency: string;
  total_amount: string;
  invoice_count: number;
  payment_method: string;
  scheduled_date: string;
  external_payment_ref: string | null;
  notes: string | null;
  created_by_label: string;
  confirmed_by_label: string | null;
  confirmed_at: string | null;
  created_at: string;
  items: PaymentItem[];
}

export interface PolicyDocument {
  id: string;
  code: string;
  title: string;
  category: string;
  content: string;
  is_active: boolean;
  created_at: string;
}

export interface APSettings {
  id: number;
  llm_provider: string;
  llm_model: string;
  llm_base_url: string;
  embedding_provider: string;
  embedding_model: string;
  auto_approve_limit: string;
  manager_approve_limit: string;
  price_variance_pct_tolerance: string;
  amount_variance_abs_tolerance: string;
  near_dup_days_window: number;
  min_ocr_confidence: string;
  updated_at: string;
}

export interface AuditLog {
  id: string;
  actor_type: string;
  actor_id: string;
  action: string;
  entity_type: string;
  entity_id: string;
  before_state: Record<string, unknown> | null;
  after_state: Record<string, unknown> | null;
  reason: string | null;
  trace_id: string | null;
  created_at: string;
}

export interface AnalyticsOverview {
  kpis: {
    total_invoices: number;
    total_ap_volume: number;
    pending_liability: number;
    settled_spend: number;
    stp_rate_pct: number;
    open_exceptions: number;
    avg_approval_cycle_mins: number;
    active_payment_batches: number;
  };
  status_breakdown: Array<{ status: string; count: number }>;
  exception_breakdown: Array<{ code: string; count: number }>;
  spend_by_vendor: Array<{ vendor: string; amount: number }>;
  aging_buckets: Array<{ bucket: string; amount: number }>;
}
