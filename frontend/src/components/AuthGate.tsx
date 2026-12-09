import React, { useState } from "react";
import { ArrowLeft } from "lucide-react";
import { api, ApiError, setStoredAdminKey } from "../api";
import { Button } from "./Button";
import { Input } from "./Input";
import { LogoMark } from "./LogoMark";
import { ThemeToggle } from "./ThemeToggle";

interface AuthGateProps {
  initialMessage?: string;
  onAuthenticated: () => void;
  onBackToLanding?: () => void;
}

const DEPTH_CHIPS: Array<{
  label: "ALLOW" | "PAUSE" | "BLOCK";
  action: string;
  left: string;
  top: string;
  delay: string;
  depth: number;
}> = [
  { label: "ALLOW", action: "get_order", left: "14%", top: "24%", delay: "0s", depth: 0.6 },
  { label: "PAUSE", action: "issue_refund", left: "78%", top: "28%", delay: "-3s", depth: 0.9 },
  { label: "BLOCK", action: "drop_table", left: "18%", top: "70%", delay: "-5.5s", depth: 1.1 },
  { label: "ALLOW", action: "update_stock", left: "76%", top: "68%", delay: "-1.5s", depth: 0.7 },
];

export function AuthGate({
  initialMessage = "",
  onAuthenticated,
  onBackToLanding,
}: AuthGateProps) {
  const [rawKey, setRawKey] = useState("");
  const [error, setError] = useState(initialMessage);
  const [loading, setLoading] = useState(false);
  const [parallax, setParallax] = useState({ x: 0, y: 0 });

  function handleMouseMove(e: React.MouseEvent<HTMLDivElement>) {
    if (window.innerWidth < 768) return;
    if (window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) return;
    const nx = (e.clientX / window.innerWidth - 0.5) * 14;
    const ny = (e.clientY / window.innerHeight - 0.5) * 10;
    setParallax({ x: nx, y: ny });
  }

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    const trimmed = rawKey.trim();
    if (!trimmed) {
      setError("Enter an admin API key.");
      return;
    }
    setLoading(true);
    setError("");
    try {
      await api.verifyAdminKey(trimmed);
      setStoredAdminKey(trimmed);
      setRawKey("");
      onAuthenticated();
    } catch (err) {
      if (err instanceof ApiError && err.status === 403) {
        setError("An admin-role API key is required for the dashboard.");
      } else if (err instanceof ApiError) {
        setError(err.message);
      } else {
        setError("Cannot reach the AegisFlow backend at http://127.0.0.1:8000.");
      }
    } finally {
      setLoading(false);
    }
  }

  const toneVars: Record<"ALLOW" | "PAUSE" | "BLOCK", { bg: string; fg: string; border: string }> = {
    ALLOW: { bg: "var(--allow-bg)", fg: "var(--allow-fg)", border: "var(--allow-border)" },
    PAUSE: { bg: "var(--pause-bg)", fg: "var(--pause-fg)", border: "var(--pause-border)" },
    BLOCK: { bg: "var(--block-bg)", fg: "var(--block-fg)", border: "var(--block-border)" },
  };

  return (
    <div
      onMouseMove={handleMouseMove}
      className="relative min-h-[100dvh] overflow-hidden flex items-center justify-center p-4"
      style={{ backgroundColor: "var(--bg-page)" }}
    >
      {/* Animated 3D perspective floor + depth chips */}
      <div className="pointer-events-none fixed inset-0 overflow-hidden" aria-hidden="true">
        <div className="auth-perspective-floor" />

        {/* Central gate frame behind card */}
        <div
          className="hidden md:block absolute left-1/2 top-1/2 -translate-x-1/2 -translate-y-1/2 w-[540px] h-[380px]"
          style={{
            border: "1px solid var(--border)",
            borderRadius: "12px",
            opacity: 0.45,
            transform: `translate(calc(-50% + ${parallax.x * 0.4}px), calc(-50% + ${parallax.y * 0.4}px))`,
          }}
        />

        {DEPTH_CHIPS.map((chip, idx) => {
          const t = toneVars[chip.label];
          return (
            <div
              key={`${chip.action}-${idx}`}
              className="hidden md:flex items-center gap-2 absolute px-2.5 py-1 text-[11px] font-mono"
              style={{
                left: chip.left,
                top: chip.top,
                transform: `translate(${parallax.x * chip.depth}px, ${parallax.y * chip.depth}px)`,
              }}
            >
              <span
                className="auth-depth-chip inline-flex items-center gap-2 px-2.5 py-1"
                style={{
                  backgroundColor: t.bg,
                  color: t.fg,
                  border: `1px solid ${t.border}`,
                  borderRadius: "var(--radius-control)",
                  animationDelay: chip.delay,
                }}
              >
                <span className="font-semibold">{chip.label}</span>
                <span style={{ color: "var(--text-secondary)" }}>{chip.action}</span>
              </span>
            </div>
          );
        })}
      </div>

      {/* Top-right theme toggle */}
      <div className="fixed top-4 right-4 z-20">
        <ThemeToggle />
      </div>

      <div className="relative z-10 w-full max-w-[460px]">
        {onBackToLanding && (
          <div className="mb-3">
            <a
              href="/"
              onClick={(e) => {
                e.preventDefault();
                onBackToLanding();
              }}
              className="focus-ring inline-flex items-center gap-1.5 text-[12px] font-medium hover:underline py-1"
              style={{ color: "var(--text-secondary)", borderRadius: "var(--radius-control)" }}
            >
              <ArrowLeft size={14} />
              <span>Back to overview</span>
            </a>
          </div>
        )}

        <div
          className="w-full p-6 sm:p-8"
          style={{
            backgroundColor: "var(--bg-surface)",
            border: "1px solid var(--border)",
            borderRadius: "var(--radius-panel)",
            boxShadow: "var(--shadow-popover)",
          }}
        >
          <div className="mb-6">
            <LogoMark />
            <h1
              className="mt-5 font-semibold"
              style={{ fontSize: "22px", color: "var(--text-primary)", letterSpacing: "-0.015em" }}
            >
              Sign in to AegisFlow
            </h1>
            <p className="mt-1.5 text-[13px] leading-relaxed" style={{ color: "var(--text-secondary)" }}>
              Enter your admin API key to open Live Guard, Rollback, Evals, and Keys.
            </p>
          </div>

          <form onSubmit={handleSubmit} className="flex flex-col gap-4">
            <Input
              label="Admin API key"
              type="password"
              value={rawKey}
              onChange={(e) => setRawKey(e.target.value)}
              placeholder="Paste X-API-Key"
              autoComplete="off"
              autoFocus
              className="h-[44px] text-[14px]"
            />

            {error && (
              <p className="text-[12px]" style={{ color: "var(--block-fg)" }} role="alert">
                {error}
              </p>
            )}

            <Button type="submit" variant="primary" size="hero" disabled={loading} className="w-full">
              {loading ? "Checking key..." : "Continue to dashboard"}
            </Button>
          </form>
        </div>
      </div>
    </div>
  );
}
