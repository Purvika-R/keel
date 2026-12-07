import React, { useState } from "react";
import { useNavigate } from "react-router-dom";
import { ShieldCheck, ArrowRight, KeyRound } from "lucide-react";
import { useAuth } from "../context/AuthContext";
import { formatCurrency } from "../components/StatusBadge";

const DEMO_PASSWORDS: Record<string, string> = {
  "clerk@keelap.io": "KeelClerk2026!",
  "manager@keelap.io": "KeelManager2026!",
  "controller@keelap.io": "KeelController2026!",
};

export function LoginPage() {
  const { login, personas } = useAuth();
  const navigate = useNavigate();
  const [email, setEmail] = useState("controller@keelap.io");
  const [password, setPassword] = useState("KeelController2026!");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      await login(email, password);
      navigate("/");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Authentication failed");
    } finally {
      setBusy(false);
    }
  };

  const quickLogin = async (personaEmail: string) => {
    const pw = DEMO_PASSWORDS[personaEmail] || "";
    setEmail(personaEmail);
    setPassword(pw);
    if (!pw) return;
    setError(null);
    setBusy(true);
    try {
      await login(personaEmail, pw);
      navigate("/");
    } catch (err) {
      setError(err instanceof Error ? err.message : "Sign-in failed");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="min-h-screen bg-canvas flex">
      {/* Left Institutional Manifesto */}
      <div className="hidden lg:flex lg:w-[46%] bg-[#101D2C] text-[#F2EFE8] p-12 flex-col justify-between border-r border-[#1E3147]">
        <div>
          <div className="flex items-baseline gap-2.5">
            <span className="font-serif text-4xl text-white">Keel</span>
            <span className="font-mono text-xs tracking-[0.2em] uppercase text-[#C9A65B] border border-[#C9A65B]/40 px-2 py-0.5 rounded">
              AP Department
            </span>
          </div>
          <p className="font-serif italic text-3xl text-[#E6E0D4] mt-16 leading-snug">
            “Replace a department, not a task.”
          </p>
          <p className="text-sm text-[#9CA7B6] mt-5 leading-relaxed max-w-md">
            End-to-end Accounts Payable operations combining PyMuPDF & Tesseract OCR, multi-signal vendor BEC
            verification, deterministic 3-way PO matching, LangGraph tool-calling investigation agents, and
            role-enforced payment settlement.
          </p>
        </div>

        <div className="grid grid-cols-2 gap-6 pt-8 border-t border-[#1F3147] text-xs">
          <div>
            <p className="font-mono uppercase tracking-wider text-[#C9A65B]">AI Agents</p>
            <p className="text-[#CBD3DD] mt-1">LangGraph + Ollama / OpenAI + pgvector RAG</p>
          </div>
          <div>
            <p className="font-mono uppercase tracking-wider text-[#C9A65B]">Controls</p>
            <p className="text-[#CBD3DD] mt-1">Deterministic Decimal math, RBAC limits & 2-step settlement</p>
          </div>
        </div>
      </div>

      {/* Right Sign-in & Role Switcher */}
      <div className="flex-1 flex items-center justify-center p-8">
        <div className="w-full max-w-md space-y-8">
          <div>
            <p className="text-[11px] font-mono uppercase tracking-widest text-muted">Operator Access</p>
            <h1 className="font-serif text-4xl text-ink mt-1">Sign in to Keel AP</h1>
          </div>

          <form onSubmit={submit} className="bg-paper border border-rule p-6 rounded-md space-y-4 shadow-sm">
            <div>
              <label className="block text-xs font-semibold text-ink mb-1">Work Email</label>
              <input
                type="email"
                required
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                className="w-full px-3 py-2 text-sm bg-canvas border border-rule rounded focus:outline-none focus:border-navy font-mono"
              />
            </div>
            <div>
              <label className="block text-xs font-semibold text-ink mb-1">Password</label>
              <input
                type="password"
                required
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                className="w-full px-3 py-2 text-sm bg-canvas border border-rule rounded focus:outline-none focus:border-navy font-mono"
              />
            </div>

            {error && (
              <div className="p-2.5 text-xs bg-[#FCEEEF] border border-[#ECC0C6] text-crimsonFin rounded">
                {error}
              </div>
            )}

            <button
              type="submit"
              disabled={busy}
              className="w-full py-2.5 bg-navy text-white text-sm font-semibold rounded hover:bg-navy/90 inline-flex items-center justify-center gap-2 disabled:opacity-50"
            >
              <KeyRound className="w-4 h-4" />
              {busy ? "Verifying Credentials..." : "Sign In"}
            </button>
          </form>

          {personas.length > 0 && (
            <div className="space-y-2.5">
              <p className="text-[11px] font-mono uppercase tracking-wider text-muted flex items-center gap-1.5">
                <ShieldCheck className="w-3.5 h-3.5 text-navy" />
                Seeded RBAC Authority Personas (1-Click Switch)
              </p>
              <div className="divide-y divide-rule border border-rule rounded-md bg-paper overflow-hidden">
                {personas.map((p) => (
                  <button
                    key={p.email}
                    type="button"
                    onClick={() => quickLogin(p.email)}
                    className="w-full px-4 py-2.5 flex items-center justify-between hover:bg-canvas text-left transition-colors"
                  >
                    <div>
                      <p className="text-xs font-semibold text-ink">
                        {p.full_name}{" "}
                        <span className="font-mono text-[10px] text-brass uppercase ml-1">
                          {p.role.replace(/_/g, " ")}
                        </span>
                      </p>
                      <p className="text-[11px] font-mono text-muted">{p.email}</p>
                    </div>
                    <div className="flex items-center gap-2 text-xs font-mono text-navy">
                      <span>
                        {Number(p.approval_limit_usd) >= 500000
                          ? "Unlimited"
                          : `≤ ${formatCurrency(p.approval_limit_usd)}`}
                      </span>
                      <ArrowRight className="w-3.5 h-3.5" />
                    </div>
                  </button>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
