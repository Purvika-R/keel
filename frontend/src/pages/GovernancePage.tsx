import React, { useEffect, useState } from "react";
import { BookOpen, Search, Cpu, History, Plus } from "lucide-react";
import { apiFetch } from "../api/client";
import type { APSettings, AuditLog, PolicyDocument } from "../types/ap";

export function GovernancePage() {
  const [tab, setTab] = useState<"policies" | "audit" | "settings">("policies");
  const [policies, setPolicies] = useState<PolicyDocument[]>([]);
  const [auditLogs, setAuditLogs] = useState<AuditLog[]>([]);
  const [settings, setSettings] = useState<APSettings | null>(null);
  const [ollamaModels, setOllamaModels] = useState<string[]>([]);
  const [ragQuery, setRagQuery] = useState("");
  const [ragHits, setRagHits] = useState<Array<{ policy_code: string; title: string; chunk_text: string; similarity: number }>>([]);
  const [newPolicy, setNewPolicy] = useState({ code: "", title: "", category: "AP_POLICY", content: "" });
  const [msg, setMsg] = useState<string | null>(null);
  const [loadingError, setLoadingError] = useState<string | null>(null);

  const loadAll = async () => {
    const [p, a, s, prov] = await Promise.all([
      apiFetch<PolicyDocument[]>("/api/policies"),
      apiFetch<AuditLog[]>("/api/analytics/audit-logs"),
      apiFetch<APSettings>("/api/settings"),
      apiFetch<{ ollama: { available: boolean; models: string[] } }>("/api/settings/providers"),
    ]);
    setPolicies(p);
    setAuditLogs(a);
    setSettings(s);
    setOllamaModels(prov.ollama?.models || []);
    setLoadingError(null);
  };

  useEffect(() => {
    loadAll().catch((err: unknown) => setLoadingError(err instanceof Error ? err.message : "Could not load governance data."));
  }, []);

  const runRagSearch = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!ragQuery.trim()) return;
    const res = await apiFetch<{ results: typeof ragHits }>("/api/policies/search", {
      method: "POST",
      body: JSON.stringify({ query: ragQuery, top_k: 4 }),
    });
    setRagHits(res.results);
  };

  const addPolicy = async (e: React.FormEvent) => {
    e.preventDefault();
    setMsg(null);
    try {
      await apiFetch("/api/policies", { method: "POST", body: JSON.stringify(newPolicy) });
      setNewPolicy({ code: "", title: "", category: "AP_POLICY", content: "" });
      setMsg("Policy created & vectorized into pgvector.");
      await loadAll();
    } catch (err) {
      setMsg(err instanceof Error ? err.message : "Failed to save policy");
    }
  };

  const saveSettings = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!settings) return;
    setMsg(null);
    try {
      const updated = await apiFetch<APSettings>("/api/settings", {
        method: "PUT",
        body: JSON.stringify(settings),
      });
      setSettings(updated);
      setMsg("Configuration updated & logged to audit trail.");
    } catch (err) {
      setMsg(err instanceof Error ? err.message : "Failed to save settings");
    }
  };

  return (
    <div className="space-y-6">
      {loadingError && <div role="alert" className="p-3 border border-[#ECC0C6] bg-[#FCEEEF] text-crimsonFin text-xs rounded">Could not load governance data: {loadingError}</div>}
      <div className="border-b border-rule pb-4">
        <p className="text-[11px] font-mono uppercase tracking-[0.16em] text-muted">Controls, Knowledge & Configuration</p>
        <h1 className="font-serif text-4xl text-ink mt-0.5">Policies, Audit Trail & AI Providers</h1>
      </div>

      <div className="flex gap-2 border-b border-rule pb-2">
        <button
          onClick={() => setTab("policies")}
          className={`px-4 py-1.5 text-xs font-semibold rounded inline-flex items-center gap-1.5 ${
            tab === "policies" ? "bg-navy text-white" : "bg-paper border border-rule text-muted"
          }`}
        >
          <BookOpen className="w-3.5 h-3.5" />
          RAG Policy Knowledge ({policies.length})
        </button>
        <button
          onClick={() => setTab("audit")}
          className={`px-4 py-1.5 text-xs font-semibold rounded inline-flex items-center gap-1.5 ${
            tab === "audit" ? "bg-navy text-white" : "bg-paper border border-rule text-muted"
          }`}
        >
          <History className="w-3.5 h-3.5" />
          Immutable Audit Trail ({auditLogs.length})
        </button>
        <button
          onClick={() => setTab("settings")}
          className={`px-4 py-1.5 text-xs font-semibold rounded inline-flex items-center gap-1.5 ${
            tab === "settings" ? "bg-navy text-white" : "bg-paper border border-rule text-muted"
          }`}
        >
          <Cpu className="w-3.5 h-3.5" />
          AI Models & Policy Tolerances
        </button>
      </div>

      {msg && (
        <div className="p-3 bg-[#EBF6F1] border border-[#B5DFCE] text-emeraldFin text-xs font-mono rounded">
          {msg}
        </div>
      )}

      {tab === "policies" && (
        <div className="grid grid-cols-1 lg:grid-cols-12 gap-6 items-start">
          <div className="lg:col-span-7 space-y-3">
            {policies.map((p) => (
              <div key={p.id} className="bg-paper border border-rule rounded-md p-4 space-y-1.5">
                <div className="flex items-center justify-between font-mono text-xs">
                  <span className="font-semibold text-navy">
                    {p.code} — {p.title}
                  </span>
                  <span className="px-2 py-0.5 bg-stone border border-rule rounded text-[10px]">{p.category}</span>
                </div>
                <p className="text-xs text-muted leading-relaxed">{p.content}</p>
              </div>
            ))}
          </div>

          <div className="lg:col-span-5 space-y-5">
            {/* Live pgvector RAG Test */}
            <form onSubmit={runRagSearch} className="bg-paper border border-rule rounded-md p-4 space-y-3">
              <h2 className="font-serif text-lg">Live pgvector RAG Retrieval Test</h2>
              <div className="flex gap-2">
                <input
                  value={ragQuery}
                  onChange={(e) => setRagQuery(e.target.value)}
                  placeholder="Ask e.g. 'bank account mismatch' or 'fuel surcharge'..."
                  className="flex-1 px-3 py-1.5 text-xs bg-canvas border border-rule rounded"
                />
                <button type="submit" className="px-3 py-1.5 bg-navy text-white text-xs rounded inline-flex items-center gap-1">
                  <Search className="w-3.5 h-3.5" />
                  Query
                </button>
              </div>
              {ragHits.map((h, i) => (
                <div key={i} className="p-2.5 bg-canvas border border-rule rounded text-xs">
                  <div className="flex justify-between font-mono font-semibold text-navy">
                    <span>{h.policy_code} — {h.title}</span>
                    <span>{Math.round(h.similarity * 100)}%</span>
                  </div>
                  <p className="text-muted mt-1">{h.chunk_text}</p>
                </div>
              ))}
            </form>

            {/* Add Policy */}
            <form onSubmit={addPolicy} className="bg-paper border border-rule rounded-md p-4 space-y-3 text-xs">
              <h2 className="font-serif text-lg">Index New Policy / Contract</h2>
              <div className="grid grid-cols-2 gap-2">
                <input
                  required
                  placeholder="Code (e.g. POL-006)"
                  value={newPolicy.code}
                  onChange={(e) => setNewPolicy({ ...newPolicy, code: e.target.value })}
                  className="px-3 py-1.5 bg-canvas border border-rule rounded font-mono"
                />
                <select
                  value={newPolicy.category}
                  onChange={(e) => setNewPolicy({ ...newPolicy, category: e.target.value })}
                  className="px-3 py-1.5 bg-canvas border border-rule rounded font-mono"
                >
                  <option value="AP_POLICY">AP_POLICY</option>
                  <option value="VENDOR_CONTRACT">VENDOR_CONTRACT</option>
                  <option value="COMPLIANCE">COMPLIANCE</option>
                </select>
              </div>
              <input
                required
                placeholder="Policy Title"
                value={newPolicy.title}
                onChange={(e) => setNewPolicy({ ...newPolicy, title: e.target.value })}
                className="w-full px-3 py-1.5 bg-canvas border border-rule rounded"
              />
              <textarea
                required
                rows={4}
                placeholder="Policy rules and thresholds..."
                value={newPolicy.content}
                onChange={(e) => setNewPolicy({ ...newPolicy, content: e.target.value })}
                className="w-full px-3 py-1.5 bg-canvas border border-rule rounded"
              />
              <button type="submit" className="px-4 py-2 bg-navy text-white font-semibold rounded inline-flex items-center gap-1.5">
                <Plus className="w-3.5 h-3.5" />
                Save & Vectorize
              </button>
            </form>
          </div>
        </div>
      )}

      {tab === "audit" && (
        <div className="bg-paper border border-rule rounded-md overflow-hidden">
          <div className="overflow-x-auto">
            <table className="w-full text-left border-collapse text-xs">
              <thead>
                <tr className="border-b border-rule text-[11px] font-mono uppercase text-muted bg-canvas/50">
                  <th className="py-2.5 px-4">Timestamp</th>
                  <th className="py-2.5 px-4">Actor</th>
                  <th className="py-2.5 px-4">Action</th>
                  <th className="py-2.5 px-4">Entity</th>
                  <th className="py-2.5 px-4">Reason / Detail</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-rule">
                {auditLogs.map((a) => (
                  <tr key={a.id} className="hover:bg-canvas/40">
                    <td className="py-2.5 px-4 font-mono text-[11px] text-muted whitespace-nowrap">
                      {new Date(a.created_at).toLocaleString()}
                    </td>
                    <td className="py-2.5 px-4 font-mono">
                      <span className="text-[10px] px-1.5 py-0.5 bg-stone border border-rule rounded mr-1.5">
                        {a.actor_type}
                      </span>
                      {a.actor_id}
                    </td>
                    <td className="py-2.5 px-4 font-mono font-semibold text-navy">{a.action}</td>
                    <td className="py-2.5 px-4 font-mono text-muted">
                      {a.entity_type} · {a.entity_id.slice(0, 8)}
                    </td>
                    <td className="py-2.5 px-4 text-ink max-w-md truncate">{a.reason || "—"}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}

      {tab === "settings" && settings && (
        <form onSubmit={saveSettings} className="bg-paper border border-rule rounded-md p-6 max-w-3xl space-y-5 text-xs">
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div>
              <label className="block font-semibold mb-1">LLM Provider</label>
              <select
                value={settings.llm_provider}
                onChange={(e) => setSettings({ ...settings, llm_provider: e.target.value })}
                className="w-full px-3 py-2 bg-canvas border border-rule rounded font-mono"
              >
                <option value="ollama">ollama (Local Free / Open-Source)</option>
                <option value="openai">openai</option>
                <option value="openai_compatible">openai_compatible (Groq / OpenRouter / vLLM)</option>
              </select>
            </div>
            <div>
              <label className="block font-semibold mb-1">
                LLM Model {ollamaModels.length > 0 && `(Detected: ${ollamaModels.join(", ")})`}
              </label>
              <input
                value={settings.llm_model}
                onChange={(e) => setSettings({ ...settings, llm_model: e.target.value })}
                className="w-full px-3 py-2 bg-canvas border border-rule rounded font-mono"
              />
            </div>
            <div>
              <label className="block font-semibold mb-1">Provider Base URL</label>
              <input
                value={settings.llm_base_url}
                onChange={(e) => setSettings({ ...settings, llm_base_url: e.target.value })}
                className="w-full px-3 py-2 bg-canvas border border-rule rounded font-mono"
              />
            </div>
            <div>
              <label className="block font-semibold mb-1">Embedding Model (768d pgvector)</label>
              <input
                value={settings.embedding_model}
                onChange={(e) => setSettings({ ...settings, embedding_model: e.target.value })}
                className="w-full px-3 py-2 bg-canvas border border-rule rounded font-mono"
              />
            </div>
          </div>

          <hr className="border-rule" />
          <h3 className="font-serif text-lg">Deterministic Financial Thresholds & Tolerances</h3>
          <div className="grid grid-cols-2 md:grid-cols-3 gap-4">
            <div>
              <label className="block font-semibold mb-1">STP Auto-Approve Limit ($)</label>
              <input
                value={settings.auto_approve_limit}
                onChange={(e) => setSettings({ ...settings, auto_approve_limit: e.target.value })}
                className="w-full px-3 py-2 bg-canvas border border-rule rounded font-mono"
              />
            </div>
            <div>
              <label className="block font-semibold mb-1">Manager Approval Limit ($)</label>
              <input
                value={settings.manager_approve_limit}
                onChange={(e) => setSettings({ ...settings, manager_approve_limit: e.target.value })}
                className="w-full px-3 py-2 bg-canvas border border-rule rounded font-mono"
              />
            </div>
            <div>
              <label className="block font-semibold mb-1">Price Variance Tolerance (%)</label>
              <input
                value={settings.price_variance_pct_tolerance}
                onChange={(e) => setSettings({ ...settings, price_variance_pct_tolerance: e.target.value })}
                className="w-full px-3 py-2 bg-canvas border border-rule rounded font-mono"
              />
            </div>
            <div>
              <label className="block font-semibold mb-1">Absolute Variance Cap ($)</label>
              <input
                value={settings.amount_variance_abs_tolerance}
                onChange={(e) => setSettings({ ...settings, amount_variance_abs_tolerance: e.target.value })}
                className="w-full px-3 py-2 bg-canvas border border-rule rounded font-mono"
              />
            </div>
            <div>
              <label className="block font-semibold mb-1">Near-Dup Window (Days)</label>
              <input
                type="number"
                value={settings.near_dup_days_window}
                onChange={(e) => setSettings({ ...settings, near_dup_days_window: Number(e.target.value) })}
                className="w-full px-3 py-2 bg-canvas border border-rule rounded font-mono"
              />
            </div>
            <div>
              <label className="block font-semibold mb-1">Min OCR Confidence (0-1)</label>
              <input
                value={settings.min_ocr_confidence}
                onChange={(e) => setSettings({ ...settings, min_ocr_confidence: e.target.value })}
                className="w-full px-3 py-2 bg-canvas border border-rule rounded font-mono"
              />
            </div>
          </div>

          <button type="submit" className="px-5 py-2 bg-navy text-white font-semibold rounded hover:bg-navy/90">
            Save Configuration
          </button>
        </form>
      )}
    </div>
  );
}
