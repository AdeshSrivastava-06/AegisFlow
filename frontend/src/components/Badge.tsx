import React from "react";

type BadgeTone = "ALLOW" | "PAUSE" | "BLOCK" | "neutral";

interface BadgeProps {
  tone?: BadgeTone;
  children: React.ReactNode;
}

export function Badge({ tone = "neutral", children }: BadgeProps) {
  const styles: Record<BadgeTone, { bg: string; fg: string; border: string; dot?: string }> = {
    ALLOW: {
      bg: "var(--allow-bg)",
      fg: "var(--allow-fg)",
      border: "var(--allow-border)",
      dot: "var(--allow-dot)",
    },
    PAUSE: {
      bg: "var(--pause-bg)",
      fg: "var(--pause-fg)",
      border: "var(--pause-border)",
      dot: "var(--pause-dot)",
    },
    BLOCK: {
      bg: "var(--block-bg)",
      fg: "var(--block-fg)",
      border: "var(--block-border)",
      dot: "var(--block-dot)",
    },
    neutral: {
      bg: "var(--bg-subtle)",
      fg: "var(--text-secondary)",
      border: "var(--border)",
    },
  };

  const s = styles[tone];
  return (
    <span
      className="inline-flex items-center gap-1.5 px-2 py-0.5 text-[12px] font-medium whitespace-nowrap"
      style={{
        backgroundColor: s.bg,
        color: s.fg,
        border: `1px solid ${s.border}`,
        borderRadius: "var(--radius-control)",
      }}
    >
      {s.dot && (
        <span
          className="inline-block w-1.5 h-1.5 rounded-full"
          style={{ backgroundColor: s.dot }}
          aria-hidden="true"
        />
      )}
      {children}
    </span>
  );
}
