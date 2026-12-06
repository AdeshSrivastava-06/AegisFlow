import React from "react";
import { X } from "lucide-react";
import { Button } from "./Button";

interface ModalProps {
  open: boolean;
  title: string;
  onClose: () => void;
  onConfirm: () => void;
  confirmLabel?: string;
  confirmVariant?: "primary" | "danger";
  busy?: boolean;
  children: React.ReactNode;
}

export function Modal({
  open,
  title,
  onClose,
  onConfirm,
  confirmLabel = "Confirm",
  confirmVariant = "primary",
  busy = false,
  children,
}: ModalProps) {
  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4"
      style={{ backgroundColor: "rgba(10, 10, 10, 0.35)" }}
      role="dialog"
      aria-modal="true"
    >
      <div
        className="w-full max-w-md p-5"
        style={{
          backgroundColor: "var(--bg-surface)",
          border: "1px solid var(--border)",
          borderRadius: "var(--radius-panel)",
          boxShadow: "var(--shadow-popover)",
        }}
      >
        <div className="flex items-center justify-between mb-3">
          <h3 className="text-[14px] font-semibold" style={{ color: "var(--text-primary)" }}>
            {title}
          </h3>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close modal"
            className="focus-ring p-1"
            style={{ color: "var(--text-secondary)", borderRadius: "var(--radius-control)" }}
          >
            <X size={16} />
          </button>
        </div>
        <div className="text-[13px] mb-5" style={{ color: "var(--text-secondary)" }}>
          {children}
        </div>
        <div className="flex items-center justify-end gap-2">
          <Button variant="secondary" onClick={onClose} disabled={busy}>
            Cancel
          </Button>
          <Button variant={confirmVariant} onClick={onConfirm} disabled={busy}>
            {busy ? "Working..." : confirmLabel}
          </Button>
        </div>
      </div>
    </div>
  );
}
