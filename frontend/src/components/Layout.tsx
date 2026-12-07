import React, { useState } from "react";
import { NavLink, Outlet, useNavigate } from "react-router-dom";
import {
  LayoutDashboard,
  FileSpreadsheet,
  ShieldAlert,
  Landmark,
  Building2,
  ClipboardList,
  BookOpen,
  Upload,
  LogOut,
  ChevronRight,
} from "lucide-react";
import { useAuth } from "../context/AuthContext";
import { UploadModal } from "./UploadModal";
import { formatCurrency } from "./StatusBadge";

const NAV_GROUPS = [
  {
    label: "Operations",
    items: [
      { to: "/", label: "Executive Desk", icon: LayoutDashboard },
      { to: "/invoices", label: "Invoice Ledger", icon: FileSpreadsheet },
      { to: "/approvals", label: "Approvals & HITL", icon: ShieldAlert },
      { to: "/payments", label: "Payment Batches", icon: Landmark },
    ],
  },
  {
    label: "Master Data",
    items: [
      { to: "/vendors", label: "Vendor Registry", icon: Building2 },
      { to: "/purchase-orders", label: "Purchase Orders", icon: ClipboardList },
    ],
  },
  {
    label: "Governance & AI",
    items: [{ to: "/governance", label: "Policies, Audit & AI", icon: BookOpen }],
  },
];

export function Layout({ onGlobalRefresh }: { onGlobalRefresh?: () => void }) {
  const { user, logout } = useAuth();
  const [uploadOpen, setUploadOpen] = useState(false);
  const navigate = useNavigate();

  return (
    <div className="min-h-screen flex bg-canvas text-ink">
      {/* Architectural Maritime Navigation Rail */}
      <aside className="w-64 shrink-0 bg-[#101D2C] text-[#E6E2D8] flex flex-col justify-between border-r border-[#1F3147]">
        <div>
          <div className="px-6 py-5 border-b border-[#1F3147]">
            <div className="flex items-baseline gap-2">
              <span className="font-serif text-3xl tracking-tight text-white">Keel</span>
              <span className="font-mono text-[10px] tracking-[0.2em] uppercase text-[#C9A65B] border border-[#C9A65B]/40 px-1.5 py-0.5 rounded">
                AP Dept
              </span>
            </div>
            <p className="text-[11px] text-[#8E9AAB] mt-1">Autonomous Financial Operations</p>
          </div>

          <nav className="px-3 py-5 space-y-6">
            {NAV_GROUPS.map((group) => (
              <div key={group.label}>
                <p className="px-3 text-[10px] font-mono uppercase tracking-[0.16em] text-[#78869B] mb-2">
                  {group.label}
                </p>
                <div className="space-y-0.5">
                  {group.items.map((item) => {
                    const Icon = item.icon;
                    return (
                      <NavLink
                        key={item.to}
                        to={item.to}
                        end={item.to === "/"}
                        className={({ isActive }) =>
                          `flex items-center justify-between px-3 py-2 text-[13px] rounded transition-colors ${
                            isActive
                              ? "bg-[#1A3049] text-white font-semibold border-l-2 border-[#C9A65B]"
                              : "text-[#B6C0CC] hover:text-white hover:bg-[#16283D]"
                          }`
                        }
                      >
                        <span className="flex items-center gap-2.5">
                          <Icon className="w-4 h-4 opacity-80" />
                          {item.label}
                        </span>
                        <ChevronRight className="w-3.5 h-3.5 opacity-30" />
                      </NavLink>
                    );
                  })}
                </div>
              </div>
            ))}
          </nav>
        </div>

        {/* Active Operator & RBAC Authority Footer */}
        <div className="p-4 border-t border-[#1F3147] bg-[#0C1622]">
          {user && (
            <div className="space-y-2.5">
              <div>
                <p className="text-xs font-semibold text-white">{user.full_name}</p>
                <p className="text-[11px] font-mono text-[#C9A65B]">{user.role.replace(/_/g, " ")}</p>
                <p className="text-[11px] text-[#8E9AAB] mt-0.5 font-mono tabular-nums">
                  Auth Limit:{" "}
                  {Number(user.approval_limit_usd) >= 500000
                    ? "Unlimited"
                    : formatCurrency(user.approval_limit_usd)}
                </p>
              </div>
              <button
                onClick={() => {
                  logout();
                  navigate("/login");
                }}
                className="w-full flex items-center justify-center gap-2 px-3 py-1.5 text-xs text-[#C8D0DA] hover:text-white bg-[#16283D] hover:bg-[#1E3652] rounded border border-[#28405D] transition-colors"
              >
                <LogOut className="w-3.5 h-3.5" />
                Switch Operator / Sign Out
              </button>
            </div>
          )}
        </div>
      </aside>

      {/* Main Content Area */}
      <div className="flex-1 flex flex-col min-w-0">
        <header className="h-14 bg-paper border-b border-rule px-7 flex items-center justify-between sticky top-0 z-30">
          <div className="flex items-center gap-4 text-xs text-muted font-mono">
            <span className="inline-flex items-center gap-1.5">
              <span className="w-2 h-2 rounded-full bg-emeraldFin" />
              LangGraph + pgvector Active
            </span>
            <span className="text-rule">|</span>
            <span>Deterministic Decimal Controls</span>
          </div>
          <div className="flex items-center gap-3">
            <button
              onClick={() => setUploadOpen(true)}
              className="inline-flex items-center gap-2 px-4 py-1.5 bg-navy text-white text-xs font-semibold tracking-wide rounded hover:bg-navy/90 transition-colors"
            >
              <Upload className="w-3.5 h-3.5" />
              Ingest Invoice
            </button>
          </div>
        </header>

        <main className="flex-1 p-7 max-w-[1440px] w-full mx-auto">
          <Outlet />
        </main>
      </div>

      <UploadModal
        open={uploadOpen}
        onClose={() => setUploadOpen(false)}
        onUploaded={() => onGlobalRefresh?.()}
      />
    </div>
  );
}
