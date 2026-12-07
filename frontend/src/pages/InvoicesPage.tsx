import React, { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Search, Download, RefreshCw } from "lucide-react";
import { apiFetch, getStoredToken } from "../api/client";
import { formatCurrency, RiskMeter, StatusBadge } from "../components/StatusBadge";
import type { InvoiceSummary } from "../types/ap";

const STATUS_TABS = [
  { key: "", label: "All Invoices" },
  { key: "EXCEPTION_HOLD", label: "Exception Hold" },
  { key: "PENDING_APPROVAL", label: "Pending Approval" },
  { key: "AUTO_APPROVED", label: "Auto Approved" },
  { key: "APPROVED", label: "Approved" },
  { key: "SCHEDULED_FOR_PAYMENT", label: "Batched" },
  { key: "PAID", label: "Paid" },
  { key: "REJECTED", label: "Rejected" },
];

export function InvoicesPage({ refreshSignal }: { refreshSignal: number }) {
  const [invoices, setInvoices] = useState<InvoiceSummary[]>([]);
  const [statusFilter, setStatusFilter] = useState("");
  const [search, setSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    setLoading(true);
    try {
      const params = new URLSearchParams();
      if (statusFilter) params.set("status", statusFilter);
      if (search.trim()) params.set("search", search.trim());
      const rows = await apiFetch<InvoiceSummary[]>(`/api/invoices?${params.toString()}`);
      setInvoices(rows);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load invoices.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, [statusFilter, refreshSignal]);

  const downloadCsv = async () => {
    const token = getStoredToken();
    const res = await fetch("/api/analytics/export-csv", {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    });
    const blob = await res.blob();
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = "keel_ap_ledger_report.csv";
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-end justify-between gap-4 border-b border-rule pb-4">
        <div>
          <p className="text-[11px] font-mono uppercase tracking-[0.16em] text-muted">Accounts Payable Subledger</p>
          <h1 className="font-serif text-4xl text-ink mt-0.5">Invoice Ledger</h1>
        </div>
        <div className="flex items-center gap-2.5">
          <button
            onClick={load}
            className="px-3 py-2 text-xs font-mono border border-rule bg-paper hover:bg-stone rounded inline-flex items-center gap-1.5"
          >
            <RefreshCw className="w-3.5 h-3.5" />
            Refresh
          </button>
          <button
            onClick={downloadCsv}
            className="px-3.5 py-2 text-xs font-mono border border-rule bg-paper hover:bg-stone rounded inline-flex items-center gap-1.5"
          >
            <Download className="w-3.5 h-3.5" />
            Export CSV
          </button>
        </div>
      </div>

      {/* Filters */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex flex-wrap gap-1.5">
          {STATUS_TABS.map((t) => (
            <button
              key={t.key}
              onClick={() => setStatusFilter(t.key)}
              className={`px-3 py-1.5 text-xs rounded border transition-colors ${
                statusFilter === t.key
                  ? "bg-navy text-white border-navy font-semibold"
                  : "bg-paper text-muted border-rule hover:text-ink"
              }`}
            >
              {t.label}
            </button>
          ))}
        </div>

        <form
          onSubmit={(e) => {
            e.preventDefault();
            load();
          }}
          className="relative"
        >
          <Search className="w-3.5 h-3.5 text-muted absolute left-3 top-1/2 -translate-y-1/2" />
          <input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search invoice #, vendor, PO..."
            className="pl-8 pr-3 py-1.5 text-xs bg-paper border border-rule rounded w-64 focus:outline-none focus:border-navy font-mono"
          />
        </form>
      </div>

      {error && <div role="alert" className="p-3 border border-[#ECC0C6] bg-[#FCEEEF] text-crimsonFin text-xs rounded">Could not load the invoice ledger: {error}</div>}

      {/* Table */}
      <div className="bg-paper border border-rule rounded-md overflow-hidden">
        <div className="overflow-x-auto">
          <table className="w-full text-left border-collapse">
            <thead>
              <tr className="border-b border-rule text-[11px] font-mono uppercase tracking-wider text-muted bg-canvas/50">
                <th className="py-3 px-4">Invoice #</th>
                <th className="py-3 px-4">Vendor</th>
                <th className="py-3 px-4">PO #</th>
                <th className="py-3 px-4">Inv Date</th>
                <th className="py-3 px-4">Due Date</th>
                <th className="py-3 px-4 text-right">Total</th>
                <th className="py-3 px-4">OCR / Ext</th>
                <th className="py-3 px-4">Risk</th>
                <th className="py-3 px-4">Exceptions</th>
                <th className="py-3 px-4">Status</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-rule text-xs">
              {loading ? (
                <tr>
                  <td colSpan={10} className="py-12 text-center font-mono text-muted">
                    Loading invoice ledger...
                  </td>
                </tr>
              ) : invoices.length === 0 ? (
                <tr>
                  <td colSpan={10} className="py-12 text-center font-mono text-muted">
                    No invoices match this filter. Click "Ingest Invoice" to process a PDF or image.
                  </td>
                </tr>
              ) : (
                invoices.map((inv) => (
                  <tr key={inv.id} className="hover:bg-canvas/60 transition-colors">
                    <td className="py-3 px-4 font-mono font-semibold text-navy">
                      <Link to={`/invoices/${inv.id}`} className="hover:underline">
                        {inv.invoice_number || inv.file_name}
                      </Link>
                    </td>
                    <td className="py-3 px-4 text-ink font-medium">{inv.extracted_vendor_name || "Unresolved"}</td>
                    <td className="py-3 px-4 font-mono text-muted">{inv.extracted_po_number || "—"}</td>
                    <td className="py-3 px-4 font-mono text-muted">{inv.invoice_date || "—"}</td>
                    <td className="py-3 px-4 font-mono text-muted">{inv.due_date || "—"}</td>
                    <td className="py-3 px-4 text-right font-mono font-semibold tabular-nums">
                      {formatCurrency(inv.total_amount, inv.currency)}
                    </td>
                    <td className="py-3 px-4 font-mono text-muted tabular-nums">
                      {inv.ocr_confidence != null ? `${Math.round(inv.ocr_confidence * 100)}%` : "—"} /{" "}
                      {inv.extraction_confidence != null ? `${Math.round(inv.extraction_confidence * 100)}%` : "—"}
                    </td>
                    <td className="py-3 px-4">
                      <RiskMeter score={inv.risk_score} />
                    </td>
                    <td className="py-3 px-4">
                      <div className="flex flex-wrap gap-1 max-w-[200px]">
                        {(inv.exception_codes || []).map((c) => (
                          <span key={c} className="px-1.5 py-0.5 text-[10px] font-mono bg-stone border border-rule rounded">
                            {c}
                          </span>
                        ))}
                      </div>
                    </td>
                    <td className="py-3 px-4">
                      <StatusBadge status={inv.status} />
                    </td>
                  </tr>
                ))
              )}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}
