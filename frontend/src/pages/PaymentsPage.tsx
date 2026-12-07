import React, { useEffect, useState } from "react";
import { Landmark, Download, CheckCircle2, Send, Ban } from "lucide-react";
import { apiFetch, getStoredToken } from "../api/client";
import { formatCurrency, StatusBadge } from "../components/StatusBadge";
import type { InvoiceSummary, PaymentBatch } from "../types/ap";

export function PaymentsPage({ refreshSignal }: { refreshSignal: number }) {
  const [eligible, setEligible] = useState<InvoiceSummary[]>([]);
  const [batches, setBatches] = useState<PaymentBatch[]>([]);
  const [selectedIds, setSelectedIds] = useState<string[]>([]);
  const [method, setMethod] = useState("ACH");
  const [scheduledDate, setScheduledDate] = useState(new Date().toISOString().slice(0, 10));
  const [notes, setNotes] = useState("");
  const [confirmRefs, setConfirmRefs] = useState<Record<string, string>>({});
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);

  const load = async () => {
    setError(null);
    try {
      const [el, b] = await Promise.all([
        apiFetch<InvoiceSummary[]>("/api/payments/eligible"),
        apiFetch<PaymentBatch[]>("/api/payments/batches"),
      ]);
      setEligible(el);
      setBatches(b);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load payment data.");
    } finally {
      setLoading(false);
    }
  };

  useEffect(() => {
    load();
  }, [refreshSignal]);

  const toggle = (id: string) => {
    setSelectedIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  };

  const createBatch = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      await apiFetch("/api/payments/batches", {
        method: "POST",
        body: JSON.stringify({
          invoice_ids: selectedIds,
          payment_method: method,
          scheduled_date: scheduledDate,
          notes: notes || null,
        }),
      });
      setSelectedIds([]);
      setNotes("");
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create batch");
    } finally {
      setBusy(false);
    }
  };

  const runAction = async (fn: () => Promise<unknown>) => {
    setError(null);
    setBusy(true);
    try {
      await fn();
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Action failed");
    } finally {
      setBusy(false);
    }
  };

  const exportCsv = async (batchId: string, batchNumber: string) => {
    setError(null);
    try {
      const token = getStoredToken();
      const res = await fetch(`/api/payments/batches/${batchId}/export`, {
        headers: token ? { Authorization: `Bearer ${token}` } : {},
      });
      if (!res.ok) throw new Error(`Could not export remittance CSV (HTTP ${res.status}).`);
      const blob = await res.blob();
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = `${batchNumber}.csv`;
      a.click();
      URL.revokeObjectURL(url);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not export remittance CSV.");
    }
  };

  const selectedTotal = eligible
    .filter((i) => selectedIds.includes(i.id))
    .reduce((acc, i) => acc + Number(i.total_amount || 0), 0);

  return (
    <div className="space-y-6">
      <div className="border-b border-rule pb-4">
        <p className="text-[11px] font-mono uppercase tracking-[0.16em] text-muted">Treasury & Disbursements</p>
        <h1 className="font-serif text-4xl text-ink mt-0.5">Payment Batch Management</h1>
        <p className="text-xs text-muted mt-1">
          Only deterministically approved invoices enter disbursement batches. Settlement requires explicit treasury reference confirmation.
        </p>
      </div>

      {error && (
        <div className="p-3 bg-[#FCEEEF] border border-[#ECC0C6] text-crimsonFin text-xs rounded">{error}</div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
        {/* Eligible Invoices Builder */}
        <form onSubmit={createBatch} className="lg:col-span-5 bg-paper border border-rule rounded-md p-5 space-y-4">
          <div className="flex items-center justify-between">
            <h2 className="font-serif text-xl text-ink">Eligible Approved Invoices</h2>
            <span className="font-mono text-xs text-muted">{eligible.length} ready</span>
          </div>

          {loading ? (
            <p className="text-xs text-muted py-6 text-center font-mono">Loading eligible invoices...</p>
          ) : eligible.length === 0 ? (
            <p className="text-xs text-muted py-6 text-center font-mono">
              No unbatched APPROVED invoices available.
            </p>
          ) : (
            <div className="divide-y divide-rule border border-rule rounded max-h-72 overflow-y-auto">
              {eligible.map((inv) => (
                <label
                  key={inv.id}
                  className="flex items-center justify-between p-3 hover:bg-canvas cursor-pointer text-xs"
                >
                  <div className="flex items-center gap-3">
                    <input
                      type="checkbox"
                      checked={selectedIds.includes(inv.id)}
                      onChange={() => toggle(inv.id)}
                      className="rounded border-rule text-navy"
                    />
                    <div>
                      <p className="font-mono font-semibold text-navy">{inv.invoice_number || inv.file_name}</p>
                      <p className="text-muted">{inv.extracted_vendor_name}</p>
                    </div>
                  </div>
                  <span className="font-mono font-semibold tabular-nums">
                    {formatCurrency(inv.total_amount, inv.currency)}
                  </span>
                </label>
              ))}
            </div>
          )}

          <div className="grid grid-cols-2 gap-3 text-xs">
            <div>
              <label className="block font-semibold mb-1">Method</label>
              <select
                value={method}
                onChange={(e) => setMethod(e.target.value)}
                className="w-full px-2.5 py-2 bg-canvas border border-rule rounded font-mono"
              >
                <option value="ACH">ACH Transfer</option>
                <option value="WIRE">Fedwire</option>
                <option value="CHECK">Corporate Check</option>
              </select>
            </div>
            <div>
              <label className="block font-semibold mb-1">Value Date</label>
              <input
                type="date"
                value={scheduledDate}
                onChange={(e) => setScheduledDate(e.target.value)}
                className="w-full px-2.5 py-2 bg-canvas border border-rule rounded font-mono"
              />
            </div>
          </div>

          <input
            value={notes}
            onChange={(e) => setNotes(e.target.value)}
            placeholder="Batch memo (optional)..."
            className="w-full px-3 py-2 text-xs bg-canvas border border-rule rounded"
          />

          <div className="flex items-center justify-between pt-2 border-t border-rule">
            <div className="text-xs font-mono">
              Selected: <strong>{selectedIds.length}</strong> ({formatCurrency(selectedTotal)})
            </div>
            <button
              type="submit"
              disabled={selectedIds.length === 0 || busy}
              className="px-4 py-2 bg-navy text-white text-xs font-semibold rounded hover:bg-navy/90 disabled:opacity-40 inline-flex items-center gap-1.5"
            >
              <Landmark className="w-3.5 h-3.5" />
              Create Draft Batch
            </button>
          </div>
        </form>

        {/* Batches Tracking */}
        <div className="lg:col-span-7 space-y-4">
          <h2 className="font-serif text-xl text-ink">Disbursement Batches</h2>
          {loading ? (
            <div className="bg-paper border border-rule rounded-md p-10 text-center text-xs text-muted font-mono">Loading payment batches...</div>
          ) : batches.length === 0 ? (
            <div className="bg-paper border border-rule rounded-md p-10 text-center text-xs text-muted font-mono">
              No payment batches created yet.
            </div>
          ) : (
            batches.map((b) => (
              <div key={b.id} className="bg-paper border border-rule rounded-md p-5 space-y-4">
                <div className="flex flex-wrap items-center justify-between gap-3">
                  <div>
                    <div className="flex items-center gap-2.5">
                      <span className="font-mono text-sm font-semibold text-navy">{b.batch_number}</span>
                      <StatusBadge status={b.status} />
                    </div>
                    <p className="text-xs text-muted mt-1 font-mono">
                      {b.payment_method} · Value Date {b.scheduled_date} · {b.invoice_count} invoice(s) · Created by{" "}
                      {b.created_by_label}
                    </p>
                  </div>
                  <div className="text-right">
                    <p className="font-mono text-lg font-semibold tabular-nums">
                      {formatCurrency(b.total_amount, b.currency)}
                    </p>
                    {b.external_payment_ref && (
                      <p className="text-[11px] font-mono text-emeraldFin">
                        Bank Ref: {b.external_payment_ref}
                      </p>
                    )}
                  </div>
                </div>

                {/* Controls */}
                <div className="flex flex-wrap items-center justify-between gap-2 pt-3 border-t border-rule">
                  <button
                    onClick={() => exportCsv(b.id, b.batch_number)}
                    className="px-3 py-1.5 text-xs font-mono border border-rule bg-canvas hover:bg-stone rounded inline-flex items-center gap-1.5"
                  >
                    <Download className="w-3.5 h-3.5" />
                    Remittance CSV
                  </button>

                  <div className="flex flex-wrap items-center gap-2">
                    {b.status === "DRAFT" && (
                      <button
                        disabled={busy}
                        onClick={() =>
                          runAction(() => apiFetch(`/api/payments/batches/${b.id}/submit`, { method: "POST" }))
                        }
                        className="px-3.5 py-1.5 text-xs font-semibold bg-navy text-white rounded hover:bg-navy/90 inline-flex items-center gap-1.5"
                      >
                        <Send className="w-3.5 h-3.5" />
                        Release to Treasury
                      </button>
                    )}

                    {b.status === "SUBMITTED_FOR_PAYMENT" && (
                      <>
                        <input
                          value={confirmRefs[b.id] || ""}
                          onChange={(e) => setConfirmRefs((p) => ({ ...p, [b.id]: e.target.value }))}
                          placeholder="Bank ACH / Wire Confirmation Ref..."
                          className="px-2.5 py-1.5 text-xs font-mono bg-canvas border border-rule rounded w-56"
                        />
                        <button
                          disabled={busy}
                          onClick={() =>
                            runAction(() =>
                              apiFetch(`/api/payments/batches/${b.id}/confirm`, {
                                method: "POST",
                                body: JSON.stringify({ external_payment_ref: confirmRefs[b.id] || "" }),
                              })
                            )
                          }
                          className="px-3.5 py-1.5 text-xs font-semibold bg-emeraldFin text-white rounded hover:opacity-90 inline-flex items-center gap-1.5"
                        >
                          <CheckCircle2 className="w-3.5 h-3.5" />
                          Confirm Paid
                        </button>
                      </>
                    )}

                    {(b.status === "DRAFT" || b.status === "SUBMITTED_FOR_PAYMENT") && (
                      <button
                        disabled={busy}
                        onClick={() =>
                          runAction(() =>
                            apiFetch(`/api/payments/batches/${b.id}/cancel`, {
                              method: "POST",
                              body: JSON.stringify({ reason: "Cancelled by AP operator" }),
                            })
                          )
                        }
                        className="px-3 py-1.5 text-xs text-crimsonFin border border-[#ECC0C6] bg-[#FCEEEF] rounded inline-flex items-center gap-1"
                      >
                        <Ban className="w-3.5 h-3.5" />
                        Cancel
                      </button>
                    )}
                  </div>
                </div>
              </div>
            ))
          )}
        </div>
      </div>
    </div>
  );
}
