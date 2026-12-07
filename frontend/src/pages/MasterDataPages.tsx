import React, { useEffect, useState } from "react";
import { Building2, Plus, ClipboardList } from "lucide-react";
import { apiFetch } from "../api/client";
import { formatCurrency, StatusBadge } from "../components/StatusBadge";
import type { PurchaseOrder, Vendor } from "../types/ap";

export function VendorsPage() {
  const [vendors, setVendors] = useState<Vendor[]>([]);
  const [showCreate, setShowCreate] = useState(false);
  const [form, setForm] = useState({
    vendor_code: "",
    name: "",
    tax_id: "",
    email_domain: "",
    bank_account_last4: "",
    payment_terms_days: 30,
  });
  const [error, setError] = useState<string | null>(null);

  const load = async () => {
    try {
      setVendors(await apiFetch<Vendor[]>("/api/vendors"));
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : "Could not load vendors.");
    }
  };

  useEffect(() => {
    load();
  }, []);

  const createVendor = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      await apiFetch("/api/vendors", {
        method: "POST",
        body: JSON.stringify(form),
      });
      setShowCreate(false);
      setForm({ vendor_code: "", name: "", tax_id: "", email_domain: "", bank_account_last4: "", payment_terms_days: 30 });
      await load();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create vendor");
    }
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4 border-b border-rule pb-4">
        <div>
          <p className="text-[11px] font-mono uppercase tracking-[0.16em] text-muted">Supplier Compliance & Banking</p>
          <h1 className="font-serif text-4xl text-ink mt-0.5">Vendor Registry</h1>
        </div>
        <button
          onClick={() => setShowCreate((v) => !v)}
          className="px-4 py-2 bg-navy text-white text-xs font-semibold rounded hover:bg-navy/90 inline-flex items-center gap-1.5"
        >
          <Plus className="w-3.5 h-3.5" />
          Onboard Vendor
        </button>
      </div>

      {error && <div role="alert" className="p-3 border border-[#ECC0C6] bg-[#FCEEEF] text-crimsonFin text-xs rounded">Vendor registry: {error}</div>}

      {showCreate && (
        <form onSubmit={createVendor} className="bg-paper border border-rule rounded-md p-5 space-y-4">
          <h2 className="font-serif text-xl">New Verified Vendor</h2>
          {error && <div className="p-2.5 bg-[#FCEEEF] text-crimsonFin text-xs rounded">{error}</div>}
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-xs">
            <input
              required
              placeholder="Vendor Code (e.g. VND-1006)"
              value={form.vendor_code}
              onChange={(e) => setForm({ ...form, vendor_code: e.target.value })}
              className="px-3 py-2 bg-canvas border border-rule rounded font-mono"
            />
            <input
              required
              placeholder="Legal / Trading Name"
              value={form.name}
              onChange={(e) => setForm({ ...form, name: e.target.value })}
              className="px-3 py-2 bg-canvas border border-rule rounded"
            />
            <input
              placeholder="Tax ID / EIN"
              value={form.tax_id}
              onChange={(e) => setForm({ ...form, tax_id: e.target.value })}
              className="px-3 py-2 bg-canvas border border-rule rounded font-mono"
            />
            <input
              placeholder="Email Domain (e.g. acme.com)"
              value={form.email_domain}
              onChange={(e) => setForm({ ...form, email_domain: e.target.value })}
              className="px-3 py-2 bg-canvas border border-rule rounded font-mono"
            />
            <input
              placeholder="Bank Last 4 Digits"
              maxLength={4}
              value={form.bank_account_last4}
              onChange={(e) => setForm({ ...form, bank_account_last4: e.target.value })}
              className="px-3 py-2 bg-canvas border border-rule rounded font-mono"
            />
            <input
              type="number"
              placeholder="Net Terms (Days)"
              value={form.payment_terms_days}
              onChange={(e) => setForm({ ...form, payment_terms_days: Number(e.target.value) })}
              className="px-3 py-2 bg-canvas border border-rule rounded font-mono"
            />
          </div>
          <button type="submit" className="px-4 py-2 bg-navy text-white text-xs font-semibold rounded">
            Save & Embed Vendor Profile
          </button>
        </form>
      )}

      <div className="bg-paper border border-rule rounded-md overflow-hidden">
        <table className="w-full text-left border-collapse text-xs">
          <thead>
            <tr className="border-b border-rule text-[11px] font-mono uppercase tracking-wider text-muted bg-canvas/50">
              <th className="py-3 px-4">Code</th>
              <th className="py-3 px-4">Vendor Name</th>
              <th className="py-3 px-4">Tax ID</th>
              <th className="py-3 px-4">Bank Account</th>
              <th className="py-3 px-4">Terms</th>
              <th className="py-3 px-4">W-9</th>
              <th className="py-3 px-4">Risk</th>
              <th className="py-3 px-4">Status</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-rule">
            {vendors.map((v) => (
              <tr key={v.id} className="hover:bg-canvas/50">
                <td className="py-3 px-4 font-mono font-semibold text-navy">{v.vendor_code}</td>
                <td className="py-3 px-4">
                  <p className="font-medium text-ink">{v.name}</p>
                  <p className="text-[11px] text-muted">{v.contact_email || v.email_domain}</p>
                </td>
                <td className="py-3 px-4 font-mono text-muted">{v.tax_id || "—"}</td>
                <td className="py-3 px-4 font-mono">
                  {v.bank_account_last4 ? `****${v.bank_account_last4}` : "—"}
                </td>
                <td className="py-3 px-4 font-mono">Net {v.payment_terms_days}</td>
                <td className="py-3 px-4 font-mono">
                  <span className={v.w9_verified ? "text-emeraldFin" : "text-crimsonFin"}>
                    {v.w9_verified ? "Verified" : "Missing"}
                  </span>
                </td>
                <td className="py-3 px-4 font-mono">{v.risk_tier}</td>
                <td className="py-3 px-4">
                  <StatusBadge status={v.status} />
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}

export function PurchaseOrdersPage() {
  const [pos, setPos] = useState<PurchaseOrder[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    apiFetch<PurchaseOrder[]>("/api/purchase-orders")
      .then(setPos)
      .catch((err: unknown) => setError(err instanceof Error ? err.message : "Could not load purchase orders."))
      .finally(() => setLoading(false));
  }, []);

  return (
    <div className="space-y-6">
      <div className="border-b border-rule pb-4">
        <p className="text-[11px] font-mono uppercase tracking-[0.16em] text-muted">Procurement & 3-Way Receiving</p>
        <h1 className="font-serif text-4xl text-ink mt-0.5">Purchase Orders & Goods Receipts</h1>
      </div>

      {error && <div role="alert" className="p-3 border border-[#ECC0C6] bg-[#FCEEEF] text-crimsonFin text-xs rounded">Could not load purchase orders: {error}</div>}
      {loading ? (
        <div className="py-16 text-center font-mono text-xs text-muted">Loading purchase orders...</div>
      ) : pos.length === 0 ? (
        <div className="bg-paper border border-rule rounded-md p-10 text-center text-xs text-muted font-mono">No purchase orders found.</div>
      ) : <div className="space-y-4">
        {pos.map((po) => {
          const recByLine: Record<string, number> = {};
          po.goods_receipts.forEach((g) => {
            recByLine[g.po_line_id] = (recByLine[g.po_line_id] || 0) + Number(g.quantity_received);
          });
          return (
            <div key={po.id} className="bg-paper border border-rule rounded-md p-5 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div className="flex items-center gap-3">
                  <ClipboardList className="w-4 h-4 text-navy" />
                  <span className="font-mono text-sm font-semibold text-navy">{po.po_number}</span>
                  <StatusBadge status={po.status} />
                  <span className="text-xs text-muted font-mono">
                    {po.department} · {po.cost_center}
                  </span>
                </div>
                <div className="font-mono text-sm font-semibold tabular-nums">
                  {formatCurrency(po.total_amount, po.currency)}
                </div>
              </div>

              <div className="border border-rule rounded overflow-x-auto">
                <table className="w-full text-left border-collapse text-xs">
                  <thead>
                    <tr className="bg-canvas/70 border-b border-rule font-mono text-[10px] uppercase text-muted">
                      <th className="py-2 px-3">#</th>
                      <th className="py-2 px-3">SKU</th>
                      <th className="py-2 px-3">Description</th>
                      <th className="py-2 px-3 text-right">Ordered Qty</th>
                      <th className="py-2 px-3 text-right">Received (GRN)</th>
                      <th className="py-2 px-3 text-right">Unit Price</th>
                      <th className="py-2 px-3 text-right">Line Total</th>
                      <th className="py-2 px-3">GL</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-rule">
                    {po.line_items.map((ln) => (
                      <tr key={ln.id}>
                        <td className="py-2 px-3 font-mono text-muted">{ln.line_number}</td>
                        <td className="py-2 px-3 font-mono">{ln.sku || "—"}</td>
                        <td className="py-2 px-3 font-medium">{ln.description}</td>
                        <td className="py-2 px-3 text-right font-mono tabular-nums">{ln.quantity_ordered}</td>
                        <td className="py-2 px-3 text-right font-mono tabular-nums text-emeraldFin">
                          {recByLine[ln.id] ?? 0}
                        </td>
                        <td className="py-2 px-3 text-right font-mono tabular-nums">
                          {formatCurrency(ln.unit_price, po.currency)}
                        </td>
                        <td className="py-2 px-3 text-right font-mono tabular-nums font-semibold">
                          {formatCurrency(ln.line_total, po.currency)}
                        </td>
                        <td className="py-2 px-3 font-mono text-muted">{ln.gl_code}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          );
        })}
      </div>}
    </div>
  );
}
