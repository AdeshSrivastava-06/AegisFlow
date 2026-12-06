import { Check, X } from "lucide-react";

export interface ToastMessage {
  id: number;
  text: string;
  tone?: "ok" | "error";
}

export function Toast({
  toast,
  onDismiss,
}: {
  toast: ToastMessage | null;
  onDismiss: () => void;
}) {
  if (!toast) return null;
  const isErr = toast.tone === "error";

  return (
    <div
      className="fixed top-4 right-4 z-50 flex items-center gap-2 px-3 py-2 text-[13px]"
      style={{
        backgroundColor: "var(--bg-surface)",
        color: isErr ? "var(--block-fg)" : "var(--text-primary)",
        border: `1px solid ${isErr ? "var(--block-border)" : "var(--border)"}`,
        borderRadius: "var(--radius-control)",
        boxShadow: "var(--shadow-popover)",
      }}
      role="status"
    >
      {!isErr && <Check size={14} style={{ color: "var(--allow-fg)" }} />}
      <span>{toast.text}</span>
      <button
        type="button"
        onClick={onDismiss}
        aria-label="Dismiss message"
        className="focus-ring p-0.5"
        style={{ color: "var(--text-secondary)" }}
      >
        <X size={14} />
      </button>
    </div>
  );
}
