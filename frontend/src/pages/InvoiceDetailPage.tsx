import React, { useEffect, useState } from "react";
import { Link, useParams } from "react-router-dom";
import {
  ArrowLeft,
  CheckCircle2,
  XCircle,
  AlertTriangle,
  Bot,
  FileSearch,
  RefreshCw,
  Wrench,
  BookMarked,
  ShieldCheck,
} from "lucide-react";
import { apiFetch, getStoredToken } from "../api/client";
import { formatCurrency, RiskMeter, StatusBadge } from "../components/StatusBadge";
import { useAuth } from "../context/AuthContext";
import type { InvoiceDetail, Vendor } from "../types/ap";

export function InvoiceDetailPage() {
  const { id } = useParams<{ id: string }>();
  const { user } = useAuth();
  const [invoice, setInvoice] = useState<InvoiceDetail | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [fileUrl, setFileUrl] = useState<string | null>(null);
  const [fileError, setFileError] = useState<string | null>(null);
  const [vendors, setVendors] = useState<Vendor[]>([]);
  const [leftTab, setLeftTab] = useState<"doc" | "ocr">("doc");
  const [rightTab, setRightTab] = useState<"audit" | "agents" | "edit">("audit");
  const [rationale, setRationale] = useState("");
  const [decisionError, setDecisionError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  // Metadata correction state
  const [editPo, setEditPo] = useState("");
  const [editVendorId, setEditVendorId] = useState("");
  const [editInvNum, setEditInvNum] = useState("");

  const load = async () => {
    if (!id) return;
    try {
      const [inv, vList] = await Promise.all([
        apiFetch<InvoiceDetail>(`/api/invoices/${id}`),
        apiFetch<Vendor[]>("/api/vendors"),
      ]);
      setInvoice(inv);
      setVendors(vList);
      setEditPo(inv.extracted_po_number || "");
      setEditVendorId(inv.vendor_id || "");
      setEditInvNum(inv.invoice_number || "");
      setLoadError(null);
    } catch (err) {
      setLoadError(err instanceof Error ? err.message : "Could not load this invoice.");
    }
  };

  useEffect(() => {
    load();
  }, [id]);

  useEffect(() => {
    if (!invoice?.id) return;
    let active = true;
    let objectUrl: string | null = null;
    const token = getStoredToken();
    fetch(`/api/invoices/${invoice.id}/file`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    })
      .then(async (response) => {
        if (!response.ok) throw new Error(`Unable to load invoice file (HTTP ${response.status})`);
        return response.blob();
      })
      .then((blob) => {
        if (!active) return;
        objectUrl = URL.createObjectURL(blob);
        setFileUrl(objectUrl);
        setFileError(null);
      })
      .catch((err: unknown) => {
        if (active) setFileError(err instanceof Error ? err.message : "Unable to load invoice file");
      });
    return () => {
      active = false;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
      setFileUrl(null);
    };
  }, [invoice?.id]);

  // Auto-poll if still PROCESSING
  useEffect(() => {
    if (!invoice || invoice.status !== "PROCESSING") return;
    const timer = setInterval(load, 1500);
    return () => clearInterval(timer);
  }, [invoice?.status]);

  const submitDecision = async (decision: string) => {
    if (!invoice) return;
    setDecisionError(null);
    setBusy(true);
    try {
      await apiFetch(`/api/approvals/${invoice.id}/decide`, {
        method: "POST",
        body: JSON.stringify({ decision, rationale }),
      });
      setRationale("");
      await load();
    } catch (err) {
      setDecisionError(err instanceof Error ? err.message : "Action rejected by policy engine");
    } finally {
      setBusy(false);
    }
  };

  const saveAndReprocess = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!invoice) return;
    setBusy(true);
    try {
      await apiFetch(`/api/invoices/${invoice.id}`, {
        method: "PATCH",
        body: JSON.stringify({
          vendor_id: editVendorId || null,
          extracted_po_number: editPo || null,
          invoice_number: editInvNum || null,
        }),
      });
      await apiFetch(`/api/invoices/${invoice.id}/reprocess`, { method: "POST" });
      await load();
      setRightTab("agents");
    } catch (err) {
      setDecisionError(err instanceof Error ? err.message : "Unable to save invoice corrections.");
    } finally {
      setBusy(false);
    }
  };

  if (!invoice) {
    return loadError ? (
      <div role="alert" className="p-4 border border-[#ECC0C6] bg-[#FCEEEF] text-crimsonFin text-sm rounded">
        Unable to load invoice: {loadError} <button onClick={load} className="underline font-semibold">Retry</button>
      </div>
    ) : <div className="py-20 text-center font-mono text-xs text-muted">Loading invoice workbench...</div>;
  }

  const isPdf = invoice.mime_type.toLowerCase().includes("pdf") || invoice.file_name.toLowerCase().endsWith(".pdf");
  const canDecide = ["EXCEPTION_HOLD", "PENDING_APPROVAL", "VENDOR_CLARIFICATION", "EXTRACTION_FAILED"].includes(invoice.status);
  const canApprove = invoice.status !== "EXTRACTION_FAILED";
  const canReprocess = ["EXCEPTION_HOLD", "PENDING_APPROVAL", "VENDOR_CLARIFICATION", "EXTRACTION_FAILED", "AUTO_APPROVED", "APPROVED"].includes(invoice.status);
  const memo = invoice.ai_investigation_memo || {};

  return (
    <div className="space-y-5">
      {/* Top Breadcrumb & Summary */}
      <div className="flex flex-wrap items-center justify-between gap-4 border-b border-rule pb-4">
        <div className="flex items-center gap-3">
          <Link to="/invoices" className="p-2 border border-rule bg-paper hover:bg-stone rounded text-muted hover:text-ink">
            <ArrowLeft className="w-4 h-4" />
          </Link>
          <div>
            <div className="flex items-center gap-2.5">
              <h1 className="font-serif text-3xl text-ink">
                {invoice.invoice_number || invoice.file_name}
              </h1>
              <StatusBadge status={invoice.status} />
            </div>
            <p className="text-xs font-mono text-muted mt-0.5">
              {invoice.extracted_vendor_name || "Unknown Vendor"} · PO {invoice.extracted_po_number || "None"} ·{" "}
              <span className="text-ink font-semibold">{formatCurrency(invoice.total_amount, invoice.currency)}</span>
            </p>
          </div>
        </div>

        <div className="flex items-center gap-4">
          <div className="text-right">
            <p className="text-[10px] font-mono uppercase text-muted">Risk Score</p>
            <RiskMeter score={invoice.risk_score} />
          </div>
          <button
            onClick={async () => {
              setBusy(true);
              setDecisionError(null);
              try {
                await apiFetch(`/api/invoices/${invoice.id}/reprocess`, { method: "POST" });
                await load();
              } catch (err) {
                setDecisionError(err instanceof Error ? err.message : "Unable to reprocess this invoice.");
              } finally {
                setBusy(false);
              }
            }}
            disabled={busy || !canReprocess}
            className="px-3.5 py-2 text-xs font-mono border border-rule bg-paper hover:bg-stone rounded inline-flex items-center gap-1.5 disabled:opacity-40"
          >
            <RefreshCw className={`w-3.5 h-3.5 ${invoice.status === "PROCESSING" ? "animate-spin" : ""}`} />
            Re-run AI Pipeline
          </button>
        </div>
      </div>

      {loadError && <div role="alert" className="p-3 border border-[#ECC0C6] bg-[#FCEEEF] text-crimsonFin text-xs rounded">Refresh failed: {loadError}</div>}
      {decisionError && <div role="alert" className="p-3 border border-[#ECC0C6] bg-[#FCEEEF] text-crimsonFin text-xs rounded">{decisionError}</div>}

      {/* Split-Pane Workbench */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        {/* LEFT PANE: Source Document & Raw OCR */}
        <div className="lg:col-span-5 bg-paper border border-rule rounded-md overflow-hidden">
          <div className="flex items-center justify-between px-4 py-2.5 border-b border-rule bg-canvas/60">
            <div className="flex gap-1.5">
              <button
                onClick={() => setLeftTab("doc")}
                className={`px-3 py-1 text-xs font-medium rounded ${
                  leftTab === "doc" ? "bg-navy text-white" : "text-muted hover:text-ink"
                }`}
              >
                Source Document
              </button>
              <button
                onClick={() => setLeftTab("ocr")}
                className={`px-3 py-1 text-xs font-medium rounded ${
                  leftTab === "ocr" ? "bg-navy text-white" : "text-muted hover:text-ink"
                }`}
              >
                OCR Transcript
              </button>
            </div>
            <span className="font-mono text-[10px] text-muted">
              {invoice.ocr_engine || "pending"} ·{" "}
              {invoice.ocr_confidence != null ? `${Math.round(invoice.ocr_confidence * 100)}%` : "—"}
            </span>
          </div>

          {leftTab === "doc" ? (
            <div className="bg-[#ECE8DF] h-[680px] flex items-center justify-center overflow-auto">
              {fileError ? (
                <p className="p-4 text-xs font-mono text-crimsonFin">{fileError}</p>
              ) : !fileUrl ? (
                <p className="p-4 text-xs font-mono text-muted">Loading source document...</p>
              ) : isPdf ? (
                <iframe src={fileUrl} title={invoice.file_name} className="w-full h-full border-0" />
              ) : (
                <img src={fileUrl} alt={invoice.file_name} className="max-w-full max-h-full object-contain p-3" />
              )}
            </div>
          ) : (
            <pre className="p-4 text-[11px] font-mono text-ink bg-canvas h-[680px] overflow-auto whitespace-pre-wrap leading-relaxed">
              {invoice.ocr_text || "No OCR transcript captured yet."}
            </pre>
          )}
        </div>

        {/* RIGHT PANE: Financial Audit, PO Match, LangGraph Trace & HITL Dock */}
        <div className="lg:col-span-7 space-y-5">
          {/* Human-in-the-Loop Decision Dock */}
          {canDecide && (
            <div className="bg-paper border border-rule rounded-md p-4 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-2">
                  <ShieldCheck className="w-4 h-4 text-navy" />
                  <h2 className="text-sm font-semibold text-ink">Human-in-the-Loop Decision Dock</h2>
                </div>
                <span className="font-mono text-[11px] text-muted">
                  Acting as <strong className="text-ink">{user?.role}</strong> (Required:{" "}
                  <strong className="text-navy">{invoice.assigned_approver_role || "ANY"}</strong>)
                </span>
              </div>

              <input
                value={rationale}
                onChange={(e) => setRationale(e.target.value)}
                placeholder="Mandatory audit rationale (e.g., 'Confirmed freight addendum with Supply Chain VP' or 'Verified duplicate')..."
                className="w-full px-3 py-2 text-xs bg-canvas border border-rule rounded focus:outline-none focus:border-navy"
              />

              <div className="flex flex-wrap gap-2">
                <button
                  disabled={busy || !canApprove}
                  onClick={() => submitDecision("APPROVED")}
                  className="px-3.5 py-1.5 text-xs font-semibold bg-emeraldFin text-white rounded hover:opacity-90 inline-flex items-center gap-1.5 disabled:opacity-40"
                >
                  <CheckCircle2 className="w-3.5 h-3.5" />
                  Approve
                </button>
                {(invoice.exception_codes || []).length > 0 && (
                  <button
                    disabled={busy || !canApprove}
                    onClick={() => submitDecision("OVERRIDE_APPROVED")}
                    className="px-3.5 py-1.5 text-xs font-semibold bg-amberFin text-white rounded hover:opacity-90 inline-flex items-center gap-1.5 disabled:opacity-40"
                  >
                    <AlertTriangle className="w-3.5 h-3.5" />
                    Controller Override & Approve
                  </button>
                )}
                <button
                  disabled={busy}
                  onClick={() => submitDecision("VENDOR_CLARIFICATION")}
                  className="px-3.5 py-1.5 text-xs font-medium border border-rule bg-canvas hover:bg-stone text-ink rounded"
                >
                  Request Vendor Info
                </button>
                <button
                  disabled={busy}
                  onClick={() => submitDecision("REJECTED")}
                  className="px-3.5 py-1.5 text-xs font-semibold bg-crimsonFin text-white rounded hover:opacity-90 inline-flex items-center gap-1.5 disabled:opacity-40"
                >
                  <XCircle className="w-3.5 h-3.5" />
                  Reject Invoice
                </button>
              </div>
            </div>
          )}

          {/* Right Pane Tabs */}
          <div className="bg-paper border border-rule rounded-md overflow-hidden">
            <div className="flex border-b border-rule bg-canvas/60 px-4 pt-2 gap-2">
              <button
                onClick={() => setRightTab("audit")}
                className={`px-3.5 py-2 text-xs font-semibold border-b-2 transition-colors ${
                  rightTab === "audit" ? "border-navy text-navy" : "border-transparent text-muted hover:text-ink"
                }`}
              >
                Financial Audit & 3-Way Match
              </button>
              <button
                onClick={() => setRightTab("agents")}
                className={`px-3.5 py-2 text-xs font-semibold border-b-2 transition-colors inline-flex items-center gap-1.5 ${
                  rightTab === "agents" ? "border-navy text-navy" : "border-transparent text-muted hover:text-ink"
                }`}
              >
                <Bot className="w-3.5 h-3.5" />
                AI Investigation & LangGraph Trace ({invoice.agent_traces.length})
              </button>
              <button
                onClick={() => setRightTab("edit")}
                className={`px-3.5 py-2 text-xs font-semibold border-b-2 transition-colors ${
                  rightTab === "edit" ? "border-navy text-navy" : "border-transparent text-muted hover:text-ink"
                }`}
              >
                Correct References
              </button>
            </div>

            <div className="p-5 space-y-5">
              {rightTab === "audit" && (
                <>
                  {/* Exception Banners */}
                  {(invoice.exception_codes || []).length > 0 && (
                    <div className="p-3.5 bg-[#FCEEEF] border border-[#ECC0C6] rounded space-y-1.5">
                      <p className="text-xs font-mono font-semibold text-crimsonFin uppercase">
                        Deterministic Exceptions Flagged
                      </p>
                      <div className="flex flex-wrap gap-1.5">
                        {invoice.exception_codes.map((c) => (
                          <span key={c} className="px-2 py-0.5 text-[11px] font-mono bg-white border border-[#ECC0C6] text-crimsonFin rounded">
                            {c}
                          </span>
                        ))}
                      </div>
                    </div>
                  )}

                  {/* 3 Verification Panels: Math, Vendor, Duplicate */}
                  <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
                    <div className="p-3.5 border border-rule rounded bg-canvas/50">
                      <p className="font-mono text-[10px] uppercase text-muted">Decimal Math Check</p>
                      <p className={`font-semibold mt-1 ${invoice.validation_results?.math_valid ? "text-emeraldFin" : "text-crimsonFin"}`}>
                        {invoice.validation_results?.math_valid ? "Reconciled Exact" : "Math Discrepancy"}
                      </p>
                      <p className="font-mono text-[11px] text-muted mt-1">
                        Sub {formatCurrency(invoice.subtotal)} + Tax {formatCurrency(invoice.tax_amount)} ={" "}
                        {formatCurrency(invoice.total_amount)}
                      </p>
                      {invoice.validation_results?.errors?.map((e, i) => (
                        <p key={i} className="text-[11px] text-crimsonFin mt-1">{e.message}</p>
                      ))}
                    </div>

                    <div className="p-3.5 border border-rule rounded bg-canvas/50">
                      <p className="font-mono text-[10px] uppercase text-muted">Vendor & BEC Guard</p>
                      <p className={`font-semibold mt-1 ${invoice.vendor_verification?.matched ? "text-ink" : "text-crimsonFin"}`}>
                        {invoice.vendor_verification?.vendor_name || "Unmatched Vendor"}
                      </p>
                      <div className="mt-1.5 space-y-1">
                        {invoice.vendor_verification?.checks?.map((chk, idx) => (
                          <p
                            key={idx}
                            className={`text-[11px] ${
                              chk.status === "FAILED"
                                ? "text-crimsonFin font-medium"
                                : chk.status === "WARNING"
                                ? "text-amberFin"
                                : "text-muted"
                            }`}
                          >
                            • {chk.detail}
                          </p>
                        ))}
                      </div>
                    </div>

                    <div className="p-3.5 border border-rule rounded bg-canvas/50">
                      <p className="font-mono text-[10px] uppercase text-muted">Duplicate Detection</p>
                      <p
                        className={`font-semibold mt-1 ${
                          invoice.duplicate_check?.is_duplicate || invoice.duplicate_check?.suspected_near_duplicate
                            ? "text-crimsonFin"
                            : "text-emeraldFin"
                        }`}
                      >
                        {invoice.duplicate_check?.is_duplicate
                          ? "Duplicate Blocked"
                          : invoice.duplicate_check?.suspected_near_duplicate
                          ? "Near-Duplicate Flagged"
                          : "No Duplicates Found"}
                      </p>
                      {invoice.duplicate_check?.findings?.map((f, i) => (
                        <p key={i} className="text-[11px] text-crimsonFin mt-1">
                          • [{f.layer}] {f.detail}
                        </p>
                      ))}
                    </div>
                  </div>

                  {/* Line Items & PO 3-Way Match Table */}
                  <div>
                    <div className="flex items-center justify-between mb-2">
                      <h3 className="text-xs font-mono uppercase tracking-wider text-muted">
                        Line-Level Extraction & 2-Way / 3-Way PO Match
                      </h3>
                      <span className="font-mono text-xs text-navy font-semibold">
                        {invoice.match_results?.match_status || "UNMATCHED"}
                      </span>
                    </div>
                    <div className="border border-rule rounded overflow-x-auto">
                      <table className="w-full text-left border-collapse text-xs">
                        <thead>
                          <tr className="bg-canvas/70 border-b border-rule font-mono text-[10px] uppercase text-muted">
                            <th className="py-2 px-3">#</th>
                            <th className="py-2 px-3">SKU / Description</th>
                            <th className="py-2 px-3 text-right">Qty</th>
                            <th className="py-2 px-3 text-right">Unit Price</th>
                            <th className="py-2 px-3 text-right">Line Total</th>
                            <th className="py-2 px-3">GL</th>
                            <th className="py-2 px-3">Match / Variance</th>
                          </tr>
                        </thead>
                        <tbody className="divide-y divide-rule">
                          {invoice.line_items.map((ln) => (
                            <tr key={ln.id}>
                              <td className="py-2.5 px-3 font-mono text-muted">{ln.line_number}</td>
                              <td className="py-2.5 px-3">
                                <p className="font-medium text-ink">{ln.description}</p>
                                {ln.sku && <p className="font-mono text-[10px] text-muted">{ln.sku}</p>}
                              </td>
                              <td className="py-2.5 px-3 text-right font-mono tabular-nums">{ln.quantity ?? "—"}</td>
                              <td className="py-2.5 px-3 text-right font-mono tabular-nums">
                                {formatCurrency(ln.unit_price, invoice.currency)}
                              </td>
                              <td className="py-2.5 px-3 text-right font-mono tabular-nums font-semibold">
                                {formatCurrency(ln.line_total, invoice.currency)}
                              </td>
                              <td className="py-2.5 px-3 font-mono text-[11px] text-muted">{ln.gl_code || "—"}</td>
                              <td className="py-2.5 px-3">
                                <span
                                  className={`font-mono text-[11px] ${
                                    ln.match_status === "MATCHED"
                                      ? "text-emeraldFin"
                                      : ln.match_status === "WITHIN_TOLERANCE"
                                      ? "text-amberFin"
                                      : "text-crimsonFin"
                                  }`}
                                >
                                  {ln.match_status}
                                  {ln.variance_pct ? ` (${ln.variance_pct > 0 ? "+" : ""}${ln.variance_pct}%)` : ""}
                                </span>
                              </td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </div>

                  {/* Decision History */}
                  {invoice.approval_decisions.length > 0 && (
                    <div>
                      <h3 className="text-xs font-mono uppercase tracking-wider text-muted mb-2">
                        Approval & Policy Decision History
                      </h3>
                      <div className="space-y-2">
                        {invoice.approval_decisions.map((d) => (
                          <div key={d.id} className="p-3 border border-rule rounded bg-canvas/40 text-xs">
                            <div className="flex items-center justify-between font-mono">
                              <span className="font-semibold text-ink">
                                {d.decision} — {d.decided_by_label}
                              </span>
                              <span className="text-muted">{new Date(d.created_at).toLocaleString()}</span>
                            </div>
                            <p className="text-ink mt-1">{d.rationale}</p>
                          </div>
                        ))}
                      </div>
                    </div>
                  )}
                </>
              )}

              {rightTab === "agents" && (
                <div className="space-y-5">
                  {/* Investigation Memo */}
                  {memo.executive_summary ? (
                    <div className="p-4 border border-[#C4D1E0] bg-[#F3F6FA] rounded-md space-y-2.5">
                      <div className="flex items-center justify-between">
                        <span className="text-[11px] font-mono uppercase tracking-wider text-navy font-semibold inline-flex items-center gap-1.5">
                          <FileSearch className="w-3.5 h-3.5" />
                          LangGraph Investigation Agent Memo
                        </span>
                        <span className="px-2 py-0.5 text-[10px] font-mono font-semibold bg-white border border-[#C4D1E0] text-navy rounded">
                          {memo.recommended_action}
                        </span>
                      </div>
                      <p className="text-xs text-ink leading-relaxed">{memo.executive_summary}</p>
                      {memo.key_findings && memo.key_findings.length > 0 && (
                        <ul className="list-disc list-inside text-xs text-muted space-y-1">
                          {memo.key_findings.map((f, i) => (
                            <li key={i}>{f}</li>
                          ))}
                        </ul>
                      )}
                      {memo.cited_policies && memo.cited_policies.length > 0 && (
                        <div className="flex flex-wrap gap-1.5 pt-1">
                          {memo.cited_policies.map((p) => (
                            <span key={p} className="px-2 py-0.5 text-[10px] font-mono bg-white border border-rule rounded text-navy">
                              {p}
                            </span>
                          ))}
                        </div>
                      )}
                    </div>
                  ) : (
                    <div className="p-3 border border-rule rounded bg-canvas text-xs text-muted">
                      No exception investigation was required (clean STP path).
                    </div>
                  )}

                  {/* Step-by-step LangGraph Traces */}
                  <div className="space-y-3">
                    <h3 className="text-xs font-mono uppercase tracking-wider text-muted">
                      LangGraph Execution Trace & Tool Calls
                    </h3>
                    {invoice.agent_traces.map((tr) => (
                      <div key={tr.id} className="border border-rule rounded p-3.5 bg-canvas/30 space-y-2">
                        <div className="flex items-center justify-between text-xs font-mono">
                          <span className="font-semibold text-navy">
                            Step {tr.step_order}: {tr.node_name}
                          </span>
                          <div className="flex items-center gap-2">
                            <StatusBadge status={tr.status === "COMPLETED" ? "APPROVED" : tr.status === "FLAGGED" ? "EXCEPTION_HOLD" : "PENDING_APPROVAL"} />
                            <span className="text-muted">{tr.duration_ms}ms</span>
                          </div>
                        </div>
                        <p className="text-xs text-ink">{tr.summary}</p>

                        {tr.tool_calls && tr.tool_calls.length > 0 && (
                          <div className="pt-2 space-y-1.5">
                            <p className="text-[10px] font-mono uppercase text-muted flex items-center gap-1">
                              <Wrench className="w-3 h-3" /> Tools Invoked
                            </p>
                            {tr.tool_calls.map((tc, i) => (
                              <div key={i} className="p-2 bg-paper border border-rule rounded text-[11px] font-mono">
                                <p className="text-navy font-semibold">
                                  {tc.tool}({JSON.stringify(tc.args)})
                                </p>
                                <p className="text-muted mt-1 break-all">{tc.result_preview}</p>
                              </div>
                            ))}
                          </div>
                        )}

                        {tr.rag_citations && tr.rag_citations.length > 0 && (
                          <div className="pt-2 space-y-1.5">
                            <p className="text-[10px] font-mono uppercase text-muted flex items-center gap-1">
                              <BookMarked className="w-3 h-3" /> pgvector RAG Citations
                            </p>
                            {tr.rag_citations.map((rc, i) => (
                              <div key={i} className="p-2 bg-paper border border-rule rounded text-[11px]">
                                <span className="font-mono font-semibold text-navy">
                                  {rc.policy_code} — {rc.title}
                                </span>{" "}
                                <span className="font-mono text-muted">({Math.round(rc.similarity * 100)}% sim)</span>
                                <p className="text-muted mt-0.5">{rc.chunk_text}</p>
                              </div>
                            ))}
                          </div>
                        )}
                      </div>
                    ))}
                  </div>
                </div>
              )}

              {rightTab === "edit" && (
                <form onSubmit={saveAndReprocess} className="space-y-4 max-w-md">
                  <p className="text-xs text-muted">
                    Update missing/misread PO or Vendor links and re-run the complete LangGraph verification pipeline.
                  </p>
                  <div>
                    <label className="block text-xs font-semibold mb-1">Invoice Number</label>
                    <input
                      value={editInvNum}
                      onChange={(e) => setEditInvNum(e.target.value)}
                      className="w-full px-3 py-2 text-xs font-mono bg-canvas border border-rule rounded"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-semibold mb-1">Purchase Order Reference</label>
                    <input
                      value={editPo}
                      onChange={(e) => setEditPo(e.target.value)}
                      placeholder="e.g., PO-2026-2001"
                      className="w-full px-3 py-2 text-xs font-mono bg-canvas border border-rule rounded"
                    />
                  </div>
                  <div>
                    <label className="block text-xs font-semibold mb-1">Override Vendor Master Link</label>
                    <select
                      value={editVendorId}
                      onChange={(e) => setEditVendorId(e.target.value)}
                      className="w-full px-3 py-2 text-xs bg-canvas border border-rule rounded"
                    >
                      <option value="">-- Let Agent Resolve --</option>
                      {vendors.map((v) => (
                        <option key={v.id} value={v.id}>
                          {v.vendor_code} — {v.name} ({v.status})
                        </option>
                      ))}
                    </select>
                  </div>
                  <button
                    type="submit"
                    disabled={busy || !canReprocess}
                    className="px-4 py-2 text-xs font-semibold bg-navy text-white rounded hover:bg-navy/90 disabled:opacity-40"
                  >
                    Save & Re-run Agents
                  </button>
                </form>
              )}
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
