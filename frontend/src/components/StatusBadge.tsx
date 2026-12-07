export function formatCurrency(amount: string | number | null | undefined, currency = "USD"): string {
  if (amount === null || amount === undefined || amount === "") return "—";
  const num = typeof amount === "string" ? Number(amount) : amount;
  if (Number.isNaN(num)) return "—";
  return new Intl.NumberFormat("en-US", {
    style: "currency",
    currency,
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  }).format(num);
}

const STATUS_STYLES: Record<string, { bg: string; text: string; border: string; label: string }> = {
  AUTO_APPROVED: { bg: "bg-[#EBF6F1]", text: "text-[#0E6245]", border: "border-[#B5DFCE]", label: "Auto Approved" },
  APPROVED: { bg: "bg-[#EBF6F1]", text: "text-[#0E6245]", border: "border-[#B5DFCE]", label: "Approved" },
  CONFIRMED_PAID: { bg: "bg-[#EBF6F1]", text: "text-[#0E6245]", border: "border-[#B5DFCE]", label: "Confirmed Paid" },
  PAID: { bg: "bg-[#E5F2ED]", text: "text-[#0A4A34]", border: "border-[#9FD4BE]", label: "Settled / Paid" },
  ACTIVE: { bg: "bg-[#EBF6F1]", text: "text-[#0E6245]", border: "border-[#B5DFCE]", label: "Active" },
  MATCHED_3WAY: { bg: "bg-[#EBF6F1]", text: "text-[#0E6245]", border: "border-[#B5DFCE]", label: "3-Way Match" },
  MATCHED_2WAY: { bg: "bg-[#EBF6F1]", text: "text-[#0E6245]", border: "border-[#B5DFCE]", label: "2-Way Match" },
  FULLY_RECEIVED: { bg: "bg-[#EBF6F1]", text: "text-[#0E6245]", border: "border-[#B5DFCE]", label: "Fully Received" },

  PENDING_APPROVAL: { bg: "bg-[#FDF5E8]", text: "text-[#9E5808]", border: "border-[#EED1A1]", label: "Pending Approval" },
  VENDOR_CLARIFICATION: { bg: "bg-[#FDF5E8]", text: "text-[#9E5808]", border: "border-[#EED1A1]", label: "Vendor Info Req" },
  SCHEDULED_FOR_PAYMENT: { bg: "bg-[#EDF2F7]", text: "text-[#0F2942]", border: "border-[#C4D1E0]", label: "Batched" },
  SUBMITTED_FOR_PAYMENT: { bg: "bg-[#EDF2F7]", text: "text-[#0F2942]", border: "border-[#C4D1E0]", label: "Awaiting Bank Ref" },
  DRAFT: { bg: "bg-stone", text: "text-ink", border: "border-rule", label: "Draft" },
  PROCESSING: { bg: "bg-[#EDF2F7]", text: "text-[#0F2942]", border: "border-[#C4D1E0]", label: "Agents Running" },
  ON_HOLD: { bg: "bg-[#FDF5E8]", text: "text-[#9E5808]", border: "border-[#EED1A1]", label: "On Hold" },
  PARTIALLY_RECEIVED: { bg: "bg-[#FDF5E8]", text: "text-[#9E5808]", border: "border-[#EED1A1]", label: "Partial GRN" },

  EXCEPTION_HOLD: { bg: "bg-[#FCEEEF]", text: "text-[#A61B29]", border: "border-[#ECC0C6]", label: "Exception Hold" },
  REJECTED: { bg: "bg-[#FCEEEF]", text: "text-[#A61B29]", border: "border-[#ECC0C6]", label: "Rejected" },
  EXTRACTION_FAILED: { bg: "bg-[#FCEEEF]", text: "text-[#A61B29]", border: "border-[#ECC0C6]", label: "Extraction Failed" },
  BLOCKED: { bg: "bg-[#FCEEEF]", text: "text-[#A61B29]", border: "border-[#ECC0C6]", label: "Blocked" },
  MISMATCH: { bg: "bg-[#FCEEEF]", text: "text-[#A61B29]", border: "border-[#ECC0C6]", label: "PO Mismatch" },
  CANCELLED: { bg: "bg-stone", text: "text-muted", border: "border-rule", label: "Cancelled" },
};

export function StatusBadge({ status }: { status: string }) {
  const s = STATUS_STYLES[status] || {
    bg: "bg-stone",
    text: "text-ink",
    border: "border-rule",
    label: status.replace(/_/g, " "),
  };
  return (
    <span
      className={`inline-flex items-center px-2 py-0.5 text-[11px] font-semibold tracking-wide uppercase border rounded ${s.bg} ${s.text} ${s.border}`}
    >
      {s.label}
    </span>
  );
}

export function RiskMeter({ score }: { score: number }) {
  const color =
    score >= 60 ? "bg-crimsonFin text-crimsonFin" : score >= 30 ? "bg-amberFin text-amberFin" : "bg-emeraldFin text-emeraldFin";
  return (
    <div className="inline-flex items-center gap-2">
      <div className="w-14 h-1.5 bg-stone rounded-full overflow-hidden">
        <div className={`h-full ${color.split(" ")[0]}`} style={{ width: `${Math.min(100, Math.max(4, score))}%` }} />
      </div>
      <span className={`font-mono text-xs tabular-nums font-medium ${color.split(" ")[1]}`}>{score}</span>
    </div>
  );
}
