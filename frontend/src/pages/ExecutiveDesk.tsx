import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { ArrowUpRight, AlertCircle, CheckCircle2, Clock } from "lucide-react";
import { apiFetch } from "../api/client";
import { formatCurrency, RiskMeter, StatusBadge } from "../components/StatusBadge";
import type { AnalyticsOverview, InvoiceSummary } from "../types/ap";

export function ExecutiveDesk({ refreshSignal }: { refreshSignal: number }) {
  const [overview, setOverview] = useState<AnalyticsOverview | null>(null);
  const [queue, setQueue] = useState<InvoiceSummary[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    const load = async () => {
      setLoading(true);
      try {
        const [ov, q] = await Promise.all([
          apiFetch<AnalyticsOverview>("/api/analytics/overview"),
          apiFetch<InvoiceSummary[]>("/api/approvals/queue"),
        ]);
        setOverview(ov);
        setQueue(q);
        setError(null);
      } catch (err) {
        setError(err instanceof Error ? err.message : "Could not load the financial desk.");
      } finally {
        setLoading(false);
      }
    };
    load();
  }, [refreshSignal]);

  if (loading && !overview) {
    return <div className="py-20 text-center font-mono text-xs text-muted">Loading financial ledger...</div>;
  }

  if (!overview && error) {
    return <div role="alert" className="p-4 border border-[#ECC0C6] bg-[#FCEEEF] text-crimsonFin text-sm rounded">Unable to load the financial desk: {error}. Use Refresh in the navigation to try again.</div>;
  }

  const k = overview?.kpis;

  return (
    <div className="space-y-7">
      {/* Editorial Header */}
      <div className="flex flex-wrap items-end justify-between gap-4 border-b border-rule pb-4">
        <div>
          <p className="text-[11px] font-mono uppercase tracking-[0.16em] text-muted">
            Treasury & Payables Command
          </p>
          <h1 className="font-serif text-4xl text-ink mt-0.5">Executive AP Desk</h1>
        </div>
        <div className="flex items-center gap-3 text-xs font-mono">
          <a
            href="/api/analytics/export-csv"
            onClick={(e) => {
              e.preventDefault();
              apiFetch("/api/analytics/export-csv");
            }}
            className="hidden"
          />
          <Link
            to="/approvals"
            className="px-3.5 py-2 border border-rule bg-paper hover:bg-stone rounded text-ink font-medium inline-flex items-center gap-1.5"
          >
            Review {queue.length} Open Exceptions
            <ArrowUpRight className="w-3.5 h-3.5" />
          </Link>
        </div>
      </div>

      {/* Institutional Ledger Metric Strip (No generic bloated gradient cards) */}
      <div className="grid grid-cols-1 md:grid-cols-4 bg-paper border border-rule rounded-md divide-y md:divide-y-0 md:divide-x divide-rule">
        <div className="p-5">
          <p className="text-[11px] font-mono uppercase tracking-wider text-muted">Total AP Volume</p>
          <p className="font-mono text-2xl font-semibold text-ink tabular-nums mt-2">
            {formatCurrency(k?.total_ap_volume ?? 0)}
          </p>
          <p className="text-xs text-muted mt-1.5">Across {k?.total_invoices ?? 0} processed invoices</p>
        </div>
        <div className="p-5">
          <p className="text-[11px] font-mono uppercase tracking-wider text-muted">Pending Liability</p>
          <p className="font-mono text-2xl font-semibold text-navy tabular-nums mt-2">
            {formatCurrency(k?.pending_liability ?? 0)}
          </p>
          <p className="text-xs text-muted mt-1.5">
            Settled: <span className="font-mono text-emeraldFin">{formatCurrency(k?.settled_spend ?? 0)}</span>
          </p>
        </div>
        <div className="p-5">
          <p className="text-[11px] font-mono uppercase tracking-wider text-muted">Straight-Through Rate</p>
          <p className="font-mono text-2xl font-semibold text-emeraldFin tabular-nums mt-2">
            {k?.stp_rate_pct ?? 0}%
          </p>
          <p className="text-xs text-muted mt-1.5">Avg cycle: {k?.avg_approval_cycle_mins ?? 0} mins</p>
        </div>
        <div className="p-5">
          <p className="text-[11px] font-mono uppercase tracking-wider text-muted">Human Review Queue</p>
          <p className="font-mono text-2xl font-semibold text-crimsonFin tabular-nums mt-2">
            {k?.open_exceptions ?? 0}
          </p>
          <p className="text-xs text-muted mt-1.5">{k?.active_payment_batches ?? 0} active payment batches</p>
        </div>
      </div>

      {/* Charts: Spend by Vendor + AP Aging */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        <div className="lg:col-span-7 bg-paper border border-rule rounded-md p-5">
          <div className="flex items-center justify-between mb-4">
            <div>
              <h2 className="font-serif text-xl text-ink">Vendor Spend Concentration</h2>
              <p className="text-xs text-muted">Non-rejected AP obligations by verified vendor</p>
            </div>
            <span className="font-mono text-[11px] text-muted uppercase">USD</span>
          </div>
          <div className="h-64 overflow-y-auto" role="img" aria-label="Vendor spend concentration">
            {overview && overview.spend_by_vendor.length > 0 ? (
              <div className="space-y-3 py-1">
                {overview.spend_by_vendor.map((entry) => {
                  const maxAmount = Math.max(...overview.spend_by_vendor.map((row) => row.amount), 1);
                  const width = Math.max((entry.amount / maxAmount) * 100, 1);
                  return (
                    <div key={entry.vendor} className="grid grid-cols-[minmax(90px,150px)_1fr_auto] items-center gap-3" title={`${entry.vendor}: ${formatCurrency(entry.amount)}`}>
                      <span className="truncate text-[11px] text-ink">{entry.vendor}</span>
                      <div className="h-4 rounded-sm bg-stone border border-rule overflow-hidden">
                        <div className="h-full rounded-r-sm bg-navy" style={{ width: `${width}%` }} />
                      </div>
                      <span className="font-mono text-[10px] text-muted tabular-nums">{formatCurrency(entry.amount)}</span>
                    </div>
                  );
                })}
              </div>
            ) : (
              <div className="h-full flex items-center justify-center text-xs text-muted font-mono">
                Ingest invoices to populate vendor spend distribution.
              </div>
            )}
          </div>
        </div>

        <div className="lg:col-span-5 bg-paper border border-rule rounded-md p-5">
          <div className="flex items-center justify-between mb-4">
            <div>
              <h2 className="font-serif text-xl text-ink">Payables Aging Schedule</h2>
              <p className="text-xs text-muted">Unpaid obligations bucketed against due date</p>
            </div>
          </div>
          <div className="h-64 grid grid-cols-4 gap-3 items-end border-b border-rule pb-1" role="img" aria-label="Payables aging schedule">
            {overview?.aging_buckets.map((entry, idx) => {
              const maxAmount = Math.max(...overview.aging_buckets.map((row) => row.amount), 1);
              const height = Math.max((entry.amount / maxAmount) * 100, 2);
              const color = idx === 0 ? "bg-emeraldFin" : idx === 1 ? "bg-amberFin" : "bg-crimsonFin";
              return (
                <div key={entry.bucket} className="h-full min-w-0 flex flex-col justify-end items-center gap-2" title={`${entry.bucket}: ${formatCurrency(entry.amount)}`}>
                  <span className="font-mono text-[10px] text-muted tabular-nums text-center">{formatCurrency(entry.amount)}</span>
                  <div className="w-full h-[68%] flex items-end justify-center bg-stone/70 rounded-t-sm">
                    <div className={`w-9/12 rounded-t-sm ${color}`} style={{ height: `${height}%` }} />
                  </div>
                  <span className="text-[9px] leading-tight text-center text-muted">{entry.bucket}</span>
                </div>
              );
            })}
          </div>
        </div>
      </div>

      {/* Live Exception & Approval Action Desk */}
      <div className="bg-paper border border-rule rounded-md overflow-hidden">
        <div className="px-5 py-4 border-b border-rule flex items-center justify-between bg-canvas/60">
          <div className="flex items-center gap-2">
            <AlertCircle className="w-4 h-4 text-amberFin" />
            <h2 className="font-serif text-xl text-ink">Immediate Attention Queue</h2>
          </div>
          <Link to="/invoices" className="text-xs font-mono text-navy hover:underline">
            View Full Ledger →
          </Link>
        </div>

        {queue.length === 0 ? (
          <div className="p-8 text-center text-sm text-muted flex flex-col items-center gap-2">
            <CheckCircle2 className="w-6 h-6 text-emeraldFin" />
            <span>No open invoice exceptions or pending approvals.</span>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse">
              <thead>
                <tr className="border-b border-rule text-[11px] font-mono uppercase tracking-wider text-muted bg-canvas/40">
                  <th className="py-2.5 px-4">Invoice #</th>
                  <th className="py-2.5 px-4">Vendor</th>
                  <th className="py-2.5 px-4">PO Ref</th>
                  <th className="py-2.5 px-4 text-right">Amount</th>
                  <th className="py-2.5 px-4">Risk</th>
                  <th className="py-2.5 px-4">Exceptions</th>
                  <th className="py-2.5 px-4">Required Role</th>
                  <th className="py-2.5 px-4">Status</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-rule text-sm">
                {queue.slice(0, 8).map((inv) => (
                  <tr key={inv.id} className="hover:bg-canvas/60 transition-colors">
                    <td className="py-3 px-4 font-mono text-xs font-semibold text-navy">
                      <Link to={`/invoices/${inv.id}`} className="hover:underline">
                        {inv.invoice_number || inv.file_name}
                      </Link>
                    </td>
                    <td className="py-3 px-4 text-xs text-ink">{inv.extracted_vendor_name || "Unknown"}</td>
                    <td className="py-3 px-4 font-mono text-xs text-muted">{inv.extracted_po_number || "—"}</td>
                    <td className="py-3 px-4 text-right font-mono text-xs font-semibold tabular-nums">
                      {formatCurrency(inv.total_amount, inv.currency)}
                    </td>
                    <td className="py-3 px-4">
                      <RiskMeter score={inv.risk_score} />
                    </td>
                    <td className="py-3 px-4">
                      <div className="flex flex-wrap gap-1">
                        {(inv.exception_codes || []).map((c) => (
                          <span
                            key={c}
                            className="px-1.5 py-0.5 text-[10px] font-mono bg-stone border border-rule rounded text-ink"
                          >
                            {c}
                          </span>
                        ))}
                      </div>
                    </td>
                    <td className="py-3 px-4 font-mono text-[11px] text-muted">
                      {inv.assigned_approver_role?.replace(/_/g, " ") || "—"}
                    </td>
                    <td className="py-3 px-4">
                      <StatusBadge status={inv.status} />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
