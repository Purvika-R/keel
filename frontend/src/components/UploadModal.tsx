import React, { useRef, useState } from "react";
import { Upload, X, FileText, Loader2, CheckCircle2, AlertTriangle } from "lucide-react";
import { useNavigate } from "react-router-dom";
import { apiFetch } from "../api/client";
import type { InvoiceDetail } from "../types/ap";

interface Props {
  open: boolean;
  onClose: () => void;
  onUploaded?: () => void;
}

export function UploadModal({ open, onClose, onUploaded }: Props) {
  const inputRef = useRef<HTMLInputElement | null>(null);
  const [file, setFile] = useState<File | null>(null);
  const [dragOver, setDragOver] = useState(false);
  const [uploading, setUploading] = useState(false);
  const [liveInvoice, setLiveInvoice] = useState<InvoiceDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const navigate = useNavigate();

  if (!open) return null;

  const resetAndClose = () => {
    setFile(null);
    setUploading(false);
    setLiveInvoice(null);
    setError(null);
    onClose();
  };

  const handleUpload = async () => {
    if (!file) return;
    setUploading(true);
    setError(null);
    try {
      const form = new FormData();
      form.append("file", file);
      const created = await apiFetch<InvoiceDetail>("/api/invoices/upload", {
        method: "POST",
        body: form,
      });
      setLiveInvoice(created);

      // Poll until LangGraph workflow finishes PROCESSING
      let latest = created;
      for (let i = 0; i < 45; i++) {
        if (latest.status !== "PROCESSING") break;
        await new Promise((r) => setTimeout(r, 1200));
        latest = await apiFetch<InvoiceDetail>(`/api/invoices/${created.id}`);
        setLiveInvoice(latest);
      }
      setUploading(false);
      onUploaded?.();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Upload failed");
      setUploading(false);
    }
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-ink/45 backdrop-blur-[2px] p-4">
      <div className="bg-paper border border-rule w-full max-w-xl shadow-2xl rounded-md overflow-hidden">
        <div className="flex items-center justify-between px-6 py-4 border-b border-rule bg-canvas">
          <div>
            <p className="text-[11px] font-mono uppercase tracking-widest text-muted">Document Ingestion</p>
            <h2 className="font-serif text-2xl text-ink">Process New Supplier Invoice</h2>
          </div>
          <button onClick={resetAndClose} className="p-1.5 text-muted hover:text-ink rounded">
            <X className="w-5 h-5" />
          </button>
        </div>

        <div className="p-6 space-y-5">
          {!liveInvoice ? (
            <>
              <div
                onDragOver={(e) => {
                  e.preventDefault();
                  setDragOver(true);
                }}
                onDragLeave={() => setDragOver(false)}
                onDrop={(e) => {
                  e.preventDefault();
                  setDragOver(false);
                  const f = e.dataTransfer.files?.[0];
                  if (f) setFile(f);
                }}
                onClick={() => inputRef.current?.click()}
                className={`border-2 border-dashed rounded-md p-8 text-center cursor-pointer transition-colors ${
                  dragOver ? "border-navy bg-navy/5" : "border-rule hover:border-navy/50 bg-canvas/50"
                }`}
              >
                <input
                  ref={inputRef}
                  type="file"
                  accept=".pdf,.png,.jpg,.jpeg,.webp,.tiff,.tif"
                  className="hidden"
                  onChange={(e) => setFile(e.target.files?.[0] || null)}
                />
                <Upload className="w-8 h-8 mx-auto text-navy mb-3" />
                <p className="text-sm font-medium text-ink">
                  {file ? file.name : "Drop invoice PDF or scanned image here, or browse"}
                </p>
                <p className="text-xs text-muted mt-1">
                  Supports PDF (native or scanned), PNG, JPG, TIFF. Runs PyMuPDF/Tesseract OCR + LangGraph agents.
                </p>
              </div>

              {error && (
                <div className="p-3 bg-[#FCEEEF] border border-[#ECC0C6] text-crimsonFin text-xs rounded">
                  {error}
                </div>
              )}

              <div className="flex items-center justify-end gap-3 pt-2">
                <button
                  onClick={resetAndClose}
                  className="px-4 py-2 text-sm text-muted hover:text-ink border border-rule rounded"
                >
                  Cancel
                </button>
                <button
                  disabled={!file || uploading}
                  onClick={handleUpload}
                  className="px-5 py-2 text-sm font-semibold bg-navy text-white rounded hover:bg-navy/90 disabled:opacity-40 inline-flex items-center gap-2"
                >
                  {uploading ? <Loader2 className="w-4 h-4 animate-spin" /> : <FileText className="w-4 h-4" />}
                  Ingest & Run AP Agents
                </button>
              </div>
            </>
          ) : (
            <div className="space-y-4">
              <div className="flex items-center justify-between p-3.5 bg-canvas border border-rule rounded">
                <div>
                  <p className="text-xs font-mono text-muted">{liveInvoice.file_name}</p>
                  <p className="text-sm font-semibold text-ink mt-0.5">
                    Status: <span className="font-mono">{liveInvoice.status}</span>
                  </p>
                </div>
                {liveInvoice.status === "PROCESSING" ? (
                  <Loader2 className="w-5 h-5 animate-spin text-navy" />
                ) : liveInvoice.status.includes("APPROVED") ? (
                  <CheckCircle2 className="w-5 h-5 text-emeraldFin" />
                ) : (
                  <AlertTriangle className="w-5 h-5 text-amberFin" />
                )}
              </div>

              <div className="space-y-2 max-h-60 overflow-y-auto pr-1">
                <p className="text-[11px] font-mono uppercase tracking-wider text-muted">
                  Live LangGraph Execution Trace
                </p>
                {liveInvoice.agent_traces.length === 0 ? (
                  <p className="text-xs text-muted italic">Initializing OCR & extraction pipeline...</p>
                ) : (
                  liveInvoice.agent_traces.map((t) => (
                    <div key={t.id} className="p-2.5 border border-rule rounded bg-paper text-xs">
                      <div className="flex items-center justify-between font-mono">
                        <span className="font-semibold text-navy">
                          {t.step_order}. {t.node_name}
                        </span>
                        <span className="text-muted">{t.duration_ms}ms</span>
                      </div>
                      <p className="text-ink mt-1">{t.summary}</p>
                    </div>
                  ))
                )}
              </div>

              <div className="flex items-center justify-end gap-3 pt-2 border-t border-rule">
                <button
                  onClick={resetAndClose}
                  className="px-4 py-2 text-sm text-muted hover:text-ink border border-rule rounded"
                >
                  Close
                </button>
                <button
                  onClick={() => {
                    const id = liveInvoice.id;
                    resetAndClose();
                    navigate(`/invoices/${id}`);
                  }}
                  className="px-5 py-2 text-sm font-semibold bg-navy text-white rounded hover:bg-navy/90"
                >
                  Open Invoice Workbench
                </button>
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
