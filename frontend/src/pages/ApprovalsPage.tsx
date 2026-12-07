import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ShieldAlert, ArrowRight, CheckCircle2 } from "lucide-react";
import { apiFetch } from "../api/client";
import { formatCurrency, RiskMeter, StatusBadge } from "../components/StatusBadge";
import { useAuth } from "../context/AuthContext";
import type { InvoiceSummary } from "../types/ap";

export function ApprovalsPage({ refreshSignal }: { refreshSignal: number }) {
  const { user } = useAuth();
  const [queue, setQueue] = useState<InvoiceSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const load = async () => {
      setLoading(true);
      try {
        const rows = await apiFetch<InvoiceSummary[]>("/api/approvals/queue");
        setQueue(rows);
        setError(null);
      } catch (err) {
        setError(err instanceof Error ? err.message : "Could not load the approval queue.");
      } finally {
        setLoading(false);
      }
    };
    load();
  }, [refreshSignal]);

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4 border-b border-rule pb-4">
        <div>
          <p className="text-[11px] font-mono uppercase tracking-[0.16em] text-muted">
            Human-in-the-Loop Governance
          </p>
          <h1 className="font-serif text-4xl text-ink mt-0.5">Approvals & Exception Inbox</h1>
        </div>
        <div className="px-3.5 py-2 bg-paper border border-rule rounded text-xs font-mono">
          Active Authority: <strong className="text-navy">{user?.role}</strong> (
          {Number(user?.approval_limit_usd || 0) >= 500000
            ? "Unlimited"
            : `≤ ${formatCurrency(user?.approval_limit_usd)}`}
          )
        </div>
      </div>

      {error && <div role="alert" className="p-3 border border-[#ECC0C6] bg-[#FCEEEF] text-crimsonFin text-xs rounded">Could not load approvals: {error}</div>}

      {loading ? (
        <div className="py-16 text-center font-mono text-xs text-muted">Loading HITL approval queue...</div>
      ) : queue.length === 0 ? (
        <div className="bg-paper border border-rule rounded-md p-12 text-center space-y-2">
          <CheckCircle2 className="w-8 h-8 text-emeraldFin mx-auto" />
          <p className="font-serif text-2xl text-ink">All Exceptions Cleared</p>
          <p className="text-xs text-muted">No invoices currently require human review or controller escalation.</p>
        </div>
      ) : (
        <div className="space-y-3">
          {queue.map((inv) => (
            <div
              key={inv.id}
              className="bg-paper border border-rule rounded-md p-5 flex flex-wrap items-center justify-between gap-4 hover:border-navy/40 transition-colors"
            >
              <div className="space-y-1.5 min-w-[260px]">
                <div className="flex items-center gap-2.5">
                  <ShieldAlert className="w-4 h-4 text-amberFin" />
                  <span className="font-mono text-sm font-semibold text-navy">
                    {inv.invoice_number || inv.file_name}
                  </span>
                  <StatusBadge status={inv.status} />
                </div>
                <p className="text-xs text-ink">
                  {inv.extracted_vendor_name || "Unmatched Vendor"} · PO {inv.extracted_po_number || "None"} · Due{" "}
                  <span className="font-mono">{inv.due_date || "N/A"}</span>
                </p>
                <div className="flex flex-wrap gap-1.5 pt-1">
                  {(inv.exception_codes || []).map((c) => (
                    <span key={c} className="px-2 py-0.5 text-[10px] font-mono bg-stone border border-rule rounded">
                      {c}
                    </span>
                  ))}
                </div>
              </div>

              <div className="flex items-center gap-6">
                <div className="text-right">
                  <p className="text-[10px] font-mono uppercase text-muted">Amount</p>
                  <p className="font-mono text-lg font-semibold tabular-nums">
                    {formatCurrency(inv.total_amount, inv.currency)}
                  </p>
                </div>
                <div>
                  <p className="text-[10px] font-mono uppercase text-muted">Risk</p>
                  <RiskMeter score={inv.risk_score} />
                </div>
                <div className="text-right">
                  <p className="text-[10px] font-mono uppercase text-muted">Required Role</p>
                  <p className="font-mono text-xs text-navy font-medium">
                    {inv.assigned_approver_role?.replace(/_/g, " ") || "MANAGER"}
                  </p>
                </div>
                <Link
                  to={`/invoices/${inv.id}`}
                  className="px-4 py-2 bg-navy text-white text-xs font-semibold rounded hover:bg-navy/90 inline-flex items-center gap-1.5"
                >
                  Inspect & Decide
                  <ArrowRight className="w-3.5 h-3.5" />
                </Link>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
