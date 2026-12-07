import { useEffect } from "react";
import { ArrowRight } from "lucide-react";
import { Badge } from "../components/Badge";
import { Button } from "../components/Button";
import { GatewayFlowDiagram } from "../components/GatewayFlowDiagram";
import { LiveGuardPreview } from "../components/LiveGuardPreview";
import { LogoMark } from "../components/LogoMark";
import {
  ACTION_CLASS_ROWS,
  LANDING_LATENCY_NOTE,
  LANDING_PROOF_METRICS,
} from "../data/landingProof";

interface LandingPageProps {
  onOpenDashboard: () => void;
}

const HOW_IT_WORKS_STEPS = [
  {
    num: "01",
    title: "Check",
    text: "Every proposed tool call is checked against policy rules, rate limits, and prompt-injection signals before it executes.",
  },
  {
    num: "02",
    title: "Hold",
    text: "High-risk or irreversible actions pause for human approval or sit in a timed hold queue where an operator can cancel them.",
  },
  {
    num: "03",
    title: "Rewind",
    text: "When a permitted step fails or misbehaves, AegisFlow returns saved before-state snapshots or compensating payloads in reverse chain order.",
  },
];

export function LandingPage({ onOpenDashboard }: LandingPageProps) {
  useEffect(() => {
    const sections = Array.from(document.querySelectorAll<HTMLElement>(".reveal-section"));
    if (sections.length === 0) return;

    const prefersReduced =
      typeof window !== "undefined" &&
      window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;

    if (prefersReduced || typeof IntersectionObserver === "undefined") {
      sections.forEach((el) => el.classList.add("is-visible"));
      return;
    }

    const observer = new IntersectionObserver(
      (entries) => {
        for (const entry of entries) {
          if (entry.isIntersecting) {
            entry.target.classList.add("is-visible");
            observer.unobserve(entry.target);
          }
        }
      },
      { threshold: 0.12 }
    );

    sections.forEach((el) => observer.observe(el));
    return () => observer.disconnect();
  }, []);

  function scrollToSection(id: string) {
    const el = document.getElementById(id);
    if (el) {
      el.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  }

  return (
    <div className="min-h-screen flex flex-col" style={{ backgroundColor: "var(--bg-page)" }}>
      {/* Top navigation */}
      <header
        className="sticky top-0 z-30 border-b"
        style={{
          backgroundColor: "rgba(255, 255, 255, 0.96)",
          borderColor: "var(--border)",
        }}
      >
        <div className="max-w-[1120px] mx-auto px-4 sm:px-6 h-[56px] flex items-center justify-between gap-4">
          <a
            href="/"
            onClick={(e) => {
              e.preventDefault();
              window.scrollTo({ top: 0, behavior: "smooth" });
            }}
            className="focus-ring inline-flex items-center"
            style={{ borderRadius: "var(--radius-control)" }}
          >
            <LogoMark />
          </a>

          <div className="flex items-center gap-6">
            <nav className="hidden sm:flex items-center gap-6" aria-label="Landing navigation">
              <a
                href="#how-it-works"
                onClick={(e) => {
                  e.preventDefault();
                  scrollToSection("how-it-works");
                }}
                className="focus-ring text-[13px] font-medium transition-colors duration-150 hover:underline"
                style={{ color: "var(--text-secondary)", borderRadius: "var(--radius-control)" }}
              >
                How it works
              </a>
              <a
                href="#proof"
                onClick={(e) => {
                  e.preventDefault();
                  scrollToSection("proof");
                }}
                className="focus-ring text-[13px] font-medium transition-colors duration-150 hover:underline"
                style={{ color: "var(--text-secondary)", borderRadius: "var(--radius-control)" }}
              >
                Proof
              </a>
            </nav>

            <Button variant="primary" size="sm" onClick={onOpenDashboard}>
              <span>Open dashboard</span>
              <ArrowRight size={14} />
            </Button>
          </div>
        </div>
      </header>

      {/* Hero band with masked grid */}
      <section className="relative overflow-hidden border-b" style={{ borderColor: "var(--border)" }}>
        <div className="hero-grid-bg pointer-events-none absolute inset-0" aria-hidden="true" />

        <div className="relative max-w-[1120px] mx-auto px-4 sm:px-6 pt-12 pb-14 sm:pt-16 sm:pb-20">
          <div className="max-w-[760px]">
            <h1
              className="font-semibold"
              style={{
                fontSize: "var(--text-display)",
                lineHeight: "var(--leading-display)",
                letterSpacing: "var(--tracking-display)",
                color: "var(--text-primary)",
              }}
            >
              Every agent action, checked before it runs.
            </h1>

            <p
              className="mt-5 text-[15px] sm:text-[17px] leading-relaxed max-w-[650px]"
              style={{ color: "var(--text-secondary)" }}
            >
              AegisFlow sits between AI agents and their tools and decides to allow, pause for
              approval, or block, and lets you roll back when something goes wrong.
            </p>

            <div className="mt-7 flex flex-wrap items-center gap-3">
              <Button variant="primary" onClick={onOpenDashboard}>
                <span>Open dashboard</span>
                <ArrowRight size={15} />
              </Button>
              <Button variant="secondary" onClick={() => scrollToSection("how-it-works")}>
                See how it works
              </Button>
            </div>
          </div>

          {/* Visual story: flow SVG + tilted real-component preview */}
          <div className="mt-10 sm:mt-14 grid grid-cols-1 lg:grid-cols-12 gap-6 lg:gap-8 items-center">
            <div className="lg:col-span-6 min-w-0">
              <GatewayFlowDiagram />
            </div>
            <div className="lg:col-span-6 min-w-0">
              <LiveGuardPreview />
            </div>
          </div>
        </div>
      </section>

      {/* How it works */}
      <section
        id="how-it-works"
        className="reveal-section border-b"
        style={{ backgroundColor: "var(--bg-surface)", borderColor: "var(--border)" }}
      >
        <div className="max-w-[1120px] mx-auto px-4 sm:px-6 py-12 sm:py-16">
          <h2
            className="font-semibold"
            style={{ fontSize: "20px", color: "var(--text-primary)" }}
          >
            How it works
          </h2>

          <div
            className="mt-6 grid grid-cols-1 md:grid-cols-3 divide-y md:divide-y-0 md:divide-x border"
            style={{
              borderColor: "var(--border)",
              borderRadius: "var(--radius-panel)",
              backgroundColor: "var(--bg-page)",
            }}
          >
            {HOW_IT_WORKS_STEPS.map((step) => (
              <div
                key={step.num}
                className="p-5 sm:p-6"
                style={{ borderColor: "var(--border)" }}
              >
                <div
                  className="text-[12px] font-mono font-medium"
                  style={{ color: "var(--accent)" }}
                >
                  {step.num}
                </div>
                <h3
                  className="mt-2 text-[15px] font-semibold"
                  style={{ color: "var(--text-primary)" }}
                >
                  {step.title}
                </h3>
                <p
                  className="mt-1.5 text-[13px] leading-relaxed"
                  style={{ color: "var(--text-secondary)" }}
                >
                  {step.text}
                </p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* Action classes table + honest note */}
      <section
        className="reveal-section border-b"
        style={{ backgroundColor: "var(--bg-page)", borderColor: "var(--border)" }}
      >
        <div className="max-w-[1120px] mx-auto px-4 sm:px-6 py-12 sm:py-16">
          <div className="flex flex-col sm:flex-row sm:items-baseline sm:justify-between gap-2">
            <h2
              className="font-semibold"
              style={{ fontSize: "20px", color: "var(--text-primary)" }}
            >
              Action classes
            </h2>
            <span className="text-[12px]" style={{ color: "var(--text-secondary)" }}>
              Declared per tool in the action registry
            </span>
          </div>

          <div
            className="mt-5 w-full overflow-x-auto"
            style={{
              backgroundColor: "var(--bg-surface)",
              border: "1px solid var(--border)",
              borderRadius: "var(--radius-panel)",
            }}
          >
            <table className="w-full min-w-[600px] border-collapse text-left text-[13px]">
              <thead>
                <tr
                  className="border-b"
                  style={{
                    backgroundColor: "var(--bg-subtle)",
                    borderColor: "var(--border)",
                  }}
                >
                  <th className="px-4 py-2.5 text-[12px] font-medium" style={{ color: "var(--text-secondary)" }}>
                    Class
                  </th>
                  <th className="px-4 py-2.5 text-[12px] font-medium" style={{ color: "var(--text-secondary)" }}>
                    What it is
                  </th>
                  <th className="px-4 py-2.5 text-[12px] font-medium" style={{ color: "var(--text-secondary)" }}>
                    Example
                  </th>
                  <th className="px-4 py-2.5 text-[12px] font-medium" style={{ color: "var(--text-secondary)" }}>
                    What AegisFlow does
                  </th>
                </tr>
              </thead>
              <tbody>
                {ACTION_CLASS_ROWS.map((row) => (
                  <tr
                    key={row.className}
                    className="border-b last:border-b-0"
                    style={{ borderColor: "var(--border)" }}
                  >
                    <td className="px-4 py-3 whitespace-nowrap align-top">
                      <Badge tone={row.tone}>{row.className}</Badge>
                    </td>
                    <td className="px-4 py-3 align-top" style={{ color: "var(--text-primary)" }}>
                      {row.whatItIs}
                    </td>
                    <td
                      className="px-4 py-3 whitespace-nowrap align-top font-mono text-[12px]"
                      style={{ color: "var(--text-secondary)" }}
                    >
                      {row.example}
                    </td>
                    <td className="px-4 py-3 align-top" style={{ color: "var(--text-secondary)" }}>
                      {row.whatAegisFlowDoes}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <p
            className="mt-4 px-4 py-3 text-[13px]"
            style={{
              backgroundColor: "var(--bg-surface)",
              color: "var(--text-secondary)",
              border: "1px solid var(--border)",
              borderRadius: "var(--radius-panel)",
            }}
          >
            <strong className="font-medium" style={{ color: "var(--text-primary)" }}>
              Honest boundary:
            </strong>{" "}
            Not everything can be undone. Once an external irreversible action executes, AegisFlow
            cannot roll it back — so irreversible actions are paused for approval or held before
            they run.
          </p>
        </div>
      </section>

      {/* Proof — display numerals separated by hairline dividers */}
      <section
        id="proof"
        className="reveal-section border-b"
        style={{ backgroundColor: "var(--bg-surface)", borderColor: "var(--border)" }}
      >
        <div className="max-w-[1120px] mx-auto px-4 sm:px-6 py-12 sm:py-16">
          <div className="flex flex-col sm:flex-row sm:items-baseline sm:justify-between gap-2">
            <h2
              className="font-semibold"
              style={{ fontSize: "20px", color: "var(--text-primary)" }}
            >
              Measured results
            </h2>
            <span className="text-[12px]" style={{ color: "var(--text-secondary)" }}>
              Saved outputs from evals/results/ · synthetic &amp; public test splits separated
            </span>
          </div>

          <div
            className="mt-7 grid grid-cols-1 md:grid-cols-3 divide-y md:divide-y-0 md:divide-x border-t border-b"
            style={{ borderColor: "var(--border)" }}
          >
            {LANDING_PROOF_METRICS.map((item, idx) => (
              <div
                key={item.id}
                className={`py-7 md:py-8 ${
                  idx === 0
                    ? "md:pr-8"
                    : idx === 1
                    ? "md:px-8"
                    : "md:pl-8"
                }`}
                style={{ borderColor: "var(--border)" }}
              >
                <div
                  className="font-semibold tabular-nums"
                  style={{
                    fontSize: "clamp(2.75rem, 4.2vw, 3.75rem)",
                    lineHeight: "1.05",
                    letterSpacing: "-0.03em",
                    color: "var(--text-primary)",
                  }}
                >
                  {item.figure}
                </div>
                <div
                  className="mt-2.5 text-[14px] font-semibold"
                  style={{ color: "var(--text-primary)" }}
                >
                  {item.title}
                </div>
                <p
                  className="mt-1.5 text-[13px] leading-relaxed"
                  style={{ color: "var(--text-secondary)" }}
                >
                  {item.detail}
                </p>
                <div className="mt-3 pt-2.5 border-t" style={{ borderColor: "var(--border)" }}>
                  <div className="text-[11px] font-medium" style={{ color: "var(--text-secondary)" }}>
                    {item.scope}
                  </div>
                  <div
                    className="mt-0.5 text-[11px] font-mono break-all"
                    style={{ color: "var(--text-secondary)" }}
                  >
                    {item.sourceFile}
                  </div>
                </div>
              </div>
            ))}
          </div>

          <p className="mt-4 text-[12px]" style={{ color: "var(--text-secondary)" }}>
            {LANDING_LATENCY_NOTE.text}{" "}
            <span className="font-mono">{LANDING_LATENCY_NOTE.sourceFile}</span>
          </p>
        </div>
      </section>

      {/* Footer */}
      <footer className="mt-auto" style={{ backgroundColor: "var(--bg-page)" }}>
        <div className="max-w-[1120px] mx-auto px-4 sm:px-6 py-6 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[12px]" style={{ color: "var(--text-secondary)" }}>
            <span className="font-medium" style={{ color: "var(--text-primary)" }}>
              AegisFlow
            </span>
            <span>Built on open-source models. Runs locally. No paid APIs.</span>
          </div>

          <div className="flex items-center gap-4 text-[12px]">
            <button
              type="button"
              onClick={onOpenDashboard}
              className="focus-ring font-medium hover:underline"
              style={{ color: "var(--accent)", borderRadius: "var(--radius-control)" }}
            >
              Open dashboard
            </button>
          </div>
        </div>
      </footer>
    </div>
  );
}
