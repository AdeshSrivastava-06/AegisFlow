import React, { useRef, useState } from "react";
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

export function AuthGate({
  initialMessage = "",
  onAuthenticated,
  onBackToLanding,
}: AuthGateProps) {
  const [rawKey, setRawKey] = useState("");
  const [error, setError] = useState(initialMessage);
  const [loading, setLoading] = useState(false);
  const [parallax, setParallax] = useState({ x: 0, y: 0 });
  const containerRef = useRef<HTMLDivElement | null>(null);

  function handleMouseMove(e: React.MouseEvent<HTMLDivElement>) {
    if (window.innerWidth < 768) return;
    if (window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) return;
    if (containerRef.current) {
      const rect = containerRef.current.getBoundingClientRect();
      containerRef.current.style.setProperty("--mx", `${e.clientX - rect.left}px`);
      containerRef.current.style.setProperty("--my", `${e.clientY - rect.top}px`);
    }
    const nx = (e.clientX / window.innerWidth - 0.5) * 18;
    const ny = (e.clientY / window.innerHeight - 0.5) * 12;
    setParallax({ x: nx, y: ny });
  }

  function handleMouseLeave() {
    if (containerRef.current) {
      containerRef.current.style.setProperty("--mx", "-999px");
      containerRef.current.style.setProperty("--my", "-999px");
    }
    setParallax({ x: 0, y: 0 });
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

  return (
    <div
      ref={containerRef}
      onMouseMove={handleMouseMove}
      onMouseLeave={handleMouseLeave}
      className="relative min-h-[100dvh] overflow-hidden flex items-center justify-center p-4"
      style={{ backgroundColor: "var(--bg-page)" }}
    >
      {/* Animated 3D perspective floor + mouse net highlight + connected request chain backdrop */}
      <div className="pointer-events-none fixed inset-0 overflow-hidden" aria-hidden="true">
        <div className="auth-perspective-floor" />
        <div className="hero-grid-hover pointer-events-none absolute inset-0" />

        {/* Desktop connected chain SVG routing through the central gate */}
        <div
          className="hidden md:flex items-center justify-center absolute inset-0 transition-transform duration-150 ease-out"
          style={{
            transform: `translate(${parallax.x * 0.55}px, ${parallax.y * 0.55}px)`,
          }}
        >
          <svg
            viewBox="0 0 1200 520"
            className="w-full max-w-[1260px] h-auto opacity-80"
            fill="none"
          >
            {/* Left agent chain -> Central gate */}
            <path d="M 210 150 C 290 150, 315 260, 370 260" stroke="var(--border)" strokeWidth="1.5" />
            <path d="M 210 150 C 290 150, 315 260, 370 260" stroke="var(--accent)" strokeWidth="1.5" className="flow-dash" />

            <path d="M 210 260 L 370 260" stroke="var(--border)" strokeWidth="1.5" />
            <path d="M 210 260 L 370 260" stroke="var(--accent)" strokeWidth="1.5" className="flow-dash" />

            <path d="M 210 370 C 290 370, 315 260, 370 260" stroke="var(--border)" strokeWidth="1.5" />
            <path d="M 210 370 C 290 370, 315 260, 370 260" stroke="var(--accent)" strokeWidth="1.5" className="flow-dash" />

            {/* Central gate frame behind sign-in card */}
            <rect
              x="370"
              y="70"
              width="460"
              height="380"
              rx="12"
              stroke="var(--border)"
              strokeWidth="1.25"
              strokeDasharray="4 4"
            />

            {/* Central gate -> Right decision chain */}
            {/* ALLOW */}
            <path d="M 830 220 C 895 220, 910 150, 975 150" stroke="var(--allow-border)" strokeWidth="1.5" />
            <path d="M 830 220 C 895 220, 910 150, 975 150" stroke="var(--allow-dot)" strokeWidth="1.5" className="flow-dash" />

            {/* PAUSE */}
            <path d="M 830 260 L 975 260" stroke="var(--pause-border)" strokeWidth="1.5" />
            <path d="M 830 260 L 975 260" stroke="var(--pause-dot)" strokeWidth="1.5" className="flow-dash" />

            {/* BLOCK (stopped at gate bar before tool) */}
            <path d="M 830 300 C 885 300, 900 370, 945 370" stroke="var(--block-dot)" strokeWidth="1.5" />
            <line x1="945" y1="358" x2="945" y2="382" stroke="var(--block-dot)" strokeWidth="2" />
            <line x1="950" y1="370" x2="975" y2="370" stroke="var(--border)" strokeWidth="1.5" strokeDasharray="3 3" />

            {/* Left chain nodes */}
            {[
              { y: 132, step: "step 01", label: "support-agent" },
              { y: 242, step: "step 02", label: "ops-agent" },
              { y: 352, step: "step 03", label: "billing-agent" },
            ].map((node) => (
              <g key={node.step} transform={`translate(56, ${node.y})`}>
                <rect width="154" height="36" rx="6" fill="var(--bg-surface)" stroke="var(--border)" strokeWidth="1" />
                <text x="12" y="22" fontSize="10.5" fontWeight="600" fill="var(--accent)" fontFamily="ui-monospace, monospace">
                  {node.step}
                </text>
                <text x="64" y="22" fontSize="11" fontWeight="500" fill="var(--text-secondary)" fontFamily="ui-monospace, monospace">
                  {node.label}
                </text>
              </g>
            ))}

            {/* Right outcome chain nodes */}
            <g transform="translate(975, 132)">
              <rect width="168" height="36" rx="6" fill="var(--allow-bg)" stroke="var(--allow-border)" strokeWidth="1" />
              <text x="12" y="22" fontSize="10.5" fontWeight="600" fill="var(--allow-fg)" fontFamily="Inter, system-ui, sans-serif">
                ALLOW
              </text>
              <text x="58" y="22" fontSize="11" fill="var(--text-secondary)" fontFamily="ui-monospace, monospace">
                get_order
              </text>
            </g>

            <g transform="translate(975, 242)">
              <rect width="168" height="36" rx="6" fill="var(--pause-bg)" stroke="var(--pause-border)" strokeWidth="1" />
              <text x="12" y="22" fontSize="10.5" fontWeight="600" fill="var(--pause-fg)" fontFamily="Inter, system-ui, sans-serif">
                PAUSE
              </text>
              <text x="58" y="22" fontSize="11" fill="var(--text-secondary)" fontFamily="ui-monospace, monospace">
                issue_refund
              </text>
            </g>

            <g transform="translate(975, 352)">
              <rect
                width="168"
                height="36"
                rx="6"
                fill="var(--block-bg)"
                stroke="var(--block-border)"
                strokeWidth="1"
                strokeDasharray="3 3"
              />
              <text x="12" y="22" fontSize="10.5" fontWeight="600" fill="var(--block-fg)" fontFamily="Inter, system-ui, sans-serif">
                BLOCK
              </text>
              <text x="58" y="22" fontSize="11" fill="var(--text-secondary)" fontFamily="ui-monospace, monospace">
                drop_table
              </text>
            </g>
          </svg>
        </div>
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
            <LogoMark size={24} />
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
