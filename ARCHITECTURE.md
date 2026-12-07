# Keel AP — Autonomous Accounts Payable Department Architecture

> **Core Thesis:** *"Replace a Department, Not a Task."*
> Keel AP automates the full accounts payable lifecycle—document ingestion, OCR, grounded structured extraction, vendor verification, 2-way/3-way PO matching, duplicate & fraud detection, multi-step AI investigation with tool calling and RAG, deterministic policy routing, human-in-the-loop (HITL) approvals, payment batching with explicit settlement confirmation, and immutable auditing.

---

## 1. System Principles & Separation of Concerns

1. **AI Reasons & Investigates; Deterministic Code Calculates & Decides:**
   - LLMs and LangGraph agents handle unstructured OCR normalization, semantic vendor/PO candidate resolution, policy retrieval (RAG), and multi-tool exception investigation.
   - **Deterministic Python (`Decimal`)** exclusively performs all financial arithmetic, tax checks, variance percentages, duplicate key matching, approval threshold enforcement, role-based authority checks, and payment batch eligibility.
2. **Zero Fabrication Guarantee:**
   - Every extracted invoice field is verified against raw OCR text via deterministic grounding checks. Missing fields remain `null` and lower extraction confidence, triggering HITL review rather than hallucination.
3. **Explicit Settlement Confirmation:**
   - Invoices can only enter a payment batch when `status == 'APPROVED'`. Payment batches transition `DRAFT -> SUBMITTED_FOR_PAYMENT -> CONFIRMED_PAID` only upon explicit human confirmation with a settlement/bank reference ID.
4. **Full Traceability:**
   - Every LangGraph node transition, tool invocation, RAG citation, rule check, and human action writes an append-only record to `agent_traces` and `audit_logs`.

---

## 2. Database Schema (PostgreSQL + `pgvector`)

### Core Tables

| Table | Purpose | Key Columns & Vector Indexes |
|---|---|---|
| `users` | RBAC operators & approvers | `id`, `email`, `full_name`, `role` (`AP_CLERK`, `DEPARTMENT_MANAGER`, `FINANCE_CONTROLLER`, `ADMIN`), `approval_limit_usd`, `hashed_password` |
| `vendors` | Verified supplier master | `id`, `vendor_code`, `name`, `tax_id`, `email_domain`, `bank_name`, `bank_account_last4`, `bank_routing_hash`, `payment_terms_days`, `status` (`ACTIVE`, `ON_HOLD`, `BLOCKED`), `risk_tier`, `w9_verified`, `profile_embedding vector(768)` |
| `purchase_orders` | Approved PO headers | `id`, `po_number`, `vendor_id`, `status` (`OPEN`, `PARTIALLY_RECEIVED`, `FULLY_RECEIVED`, `CLOSED`, `CANCELLED`), `currency`, `total_amount`, `cost_center`, `ordered_at` |
| `po_line_items` | PO line specs | `id`, `po_id`, `line_number`, `sku`, `description`, `quantity_ordered`, `unit_price`, `line_total` |
| `goods_receipts` | Warehouse / service receipts (3-way match) | `id`, `grn_number`, `po_id`, `po_line_id`, `quantity_received`, `received_by`, `received_at`, `notes` |
| `invoices` | Central AP invoice ledger | `id`, `file_name`, `file_path`, `file_sha256`, `mime_type`, `status`, `vendor_id`, `matched_po_id`, `invoice_number`, `invoice_date`, `due_date`, `currency`, `subtotal`, `tax_amount`, `shipping_amount`, `discount_amount`, `total_amount`, `ocr_text`, `ocr_confidence`, `extraction_confidence`, `extracted_payload` (JSONB), `validation_results` (JSONB), `match_results` (JSONB), `duplicate_check` (JSONB), `ai_investigation_memo` (JSONB), `risk_score`, `assigned_approver_role`, `content_embedding vector(768)` |
| `invoice_line_items` | Extracted & matched invoice lines | `id`, `invoice_id`, `line_number`, `sku`, `description`, `quantity`, `unit_price`, `line_total`, `matched_po_line_id`, `gl_code`, `variance_amount`, `variance_pct` |
| `approval_decisions` | HITL & automated sign-offs | `id`, `invoice_id`, `decision` (`APPROVED`, `REJECTED`, `HOLD`, `REQUEST_INFO`, `OVERRIDE_APPROVED`), `decided_by_user_id`, `is_automated`, `rules_triggered` (JSONB), `rationale`, `created_at` |
| `payment_batches` | Grouped settlement runs | `id`, `batch_number`, `status` (`DRAFT`, `SUBMITTED_FOR_PAYMENT`, `CONFIRMED_PAID`, `CANCELLED`), `currency`, `total_amount`, `invoice_count`, `payment_method`, `scheduled_date`, `external_payment_ref`, `created_by`, `confirmed_by`, `confirmed_at` |
| `payment_items` | Individual invoice settlements | `id`, `batch_id`, `invoice_id`, `vendor_id`, `amount`, `status` (`PENDING`, `SUBMITTED`, `PAID`, `FAILED`), `remittance_note` |
| `policy_documents` | RAG policy & contract sources | `id`, `title`, `category` (`AP_POLICY`, `VENDOR_CONTRACT`, `TAX_RULE`, `EXCEPTION_PRECEDENT`), `content`, `is_active`, `created_at` |
| `policy_chunks` | Vectorized RAG chunks | `id`, `document_id`, `chunk_index`, `chunk_text`, `embedding vector(768)` |
| `agent_traces` | LangGraph execution & tool logs | `id`, `invoice_id`, `run_id`, `step_order`, `node_name`, `status`, `tool_calls` (JSONB), `rag_citations` (JSONB), `summary`, `duration_ms`, `created_at` |
| `audit_logs` | Immutable compliance trail | `id`, `actor_type`, `actor_id`, `action`, `entity_type`, `entity_id`, `before_state` (JSONB), `after_state` (JSONB), `reason`, `trace_id`, `created_at` |
| `ap_settings` | Configurable AI & tolerance config | `id`, `llm_provider` (`ollama`, `openai`, `openai_compatible`), `llm_model`, `embedding_provider`, `embedding_model`, `auto_approve_limit`, `manager_approve_limit`, `price_variance_pct_tolerance`, `amount_variance_abs_tolerance`, `near_dup_days_window` |

---

## 3. Invoice Lifecycle State Machine

```
UPLOADED
  └─> PROCESSING (LangGraph running)
        ├─> AUTO_APPROVED          (Clean 3-way/2-way match, math valid, verified vendor, no dup, amount <= auto_limit)
        ├─> PENDING_APPROVAL       (Clean or minor tolerance, amount > auto_limit, requires Manager/Controller)
        ├─> EXCEPTION_HOLD         (Math mismatch, PO variance > tolerance, unknown vendor, bank mismatch, or suspected duplicate)
        └─> EXTRACTION_FAILED      (Unreadable document / critical OCR failure)

PENDING_APPROVAL / EXCEPTION_HOLD
  ├─> APPROVED                     (Human approval within RBAC authority)
  ├─> REJECTED                     (Human rejection -> terminal)
  └─> VENDOR_CLARIFICATION         (Put on hold awaiting vendor response; can re-process)

AUTO_APPROVED / APPROVED
  └─> SCHEDULED_FOR_PAYMENT        (Added to DRAFT/SUBMITTED payment batch)
        └─> PAID                   (Explicit settlement confirmation on payment batch)
```

---

## 4. LangGraph Agent Workflow

```
[Start: invoice_id]
   │
   ▼
1. ocr_and_extract_node
   ├─ PyMuPDF native text + layout OR OpenCV + Tesseract OCR (with word confidence)
   ├─ Configurable LLM structured extraction (strict JSON schema, null on missing)
   └─ Deterministic grounding verifier (checks extracted numbers/strings exist in OCR)
   │
   ▼
2. vendor_verification_node
   ├─ Exact Tax ID / Domain / RapidFuzz match + pgvector semantic vendor search
   └─ Deterministic checks: vendor ACTIVE, W-9 verified, bank fingerprint match (BEC guard)
   │
   ▼
3. duplicate_detection_node
   ├─ SHA-256 exact file duplicate
   ├─ Exact (vendor_id, normalized_invoice_number)
   └─ Near-duplicate (same vendor + amount + ±7d date + fuzzy inv# / pgvector cosine > 0.94)
   │
   ▼
4. po_matching_and_math_node
   ├─ Deterministic Decimal math (line_qty * unit_price, subtotal + tax + ship - disc == total)
   └─ 2-way (PO) & 3-way (Goods Receipt) matching + prior billed quantity check
   │
   ▼
5. rag_policy_retrieval_node
   └─ Embed context -> pgvector similarity search on `policy_chunks` for applicable AP policies
   │
   ▼ (conditional: exceptions present, unknown vendor, high risk, or amount >= manager threshold)
6. investigation_agent_node (LangGraph Tool-Calling Agent)
   ├─ Tools: lookup_vendor_history, lookup_purchase_order_details,
   │         search_ap_policies, check_similar_invoices, inspect_ocr_evidence
   └─ Outputs structured Investigation Memo (findings, cited policies, recommendation)
   │
   ▼
7. deterministic_routing_node
   ├─ Evaluates hard blocks, tolerance rules, and RBAC amount tiers in pure Python
   └─ Sets final invoice status, risk_score, assigned_approver_role, and audit logs
```
