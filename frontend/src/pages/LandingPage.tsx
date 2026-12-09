import { useEffect, useRef, useState } from "react";
import { ArrowRight } from "lucide-react";
import { Badge } from "../components/Badge";
import { Button } from "../components/Button";
import { GatewayFlowDiagram } from "../components/GatewayFlowDiagram";
import { LiveGuardPreview } from "../components/LiveGuardPreview";
import { LogoMark } from "../components/LogoMark";
import { ThemeToggle } from "../components/ThemeToggle";
import {
  ACTION_CLASS_ROWS,
  LANDING_ACTION_GATE_PANEL,
  LANDING_LATENCY_NOTE,
  LANDING_PROOF_METRICS,
} from "../data/landingProof";

interface LandingPageProps {
  onOpenDashboard: () => void;
  hasStoredKey: boolean;
  onSignOut: () => void;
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

export function LandingPage({
  onOpenDashboard,
  hasStoredKey,
  onSignOut,
}: LandingPageProps) {
  const [navScrolled, setNavScrolled] = useState(false);
  const heroRef = useRef<HTMLElement | null>(null);

  function handleHeroMouseMove(e: React.MouseEvent<HTMLElement>) {
    if (!heroRef.current) return;
    if (window.innerWidth < 768) return;
    if (window.matchMedia?.("(prefers-reduced-motion: reduce)").matches) return;
    const rect = heroRef.current.getBoundingClientRect();
    heroRef.current.style.setProperty("--mx", `${e.clientX - rect.left}px`);
    heroRef.current.style.setProperty("--my", `${e.clientY - rect.top}px`);
  }

  function handleHeroMouseLeave() {
    if (!heroRef.current) return;
    heroRef.current.style.setProperty("--mx", "-999px");
    heroRef.current.style.setProperty("--my", "-999px");
  }

  useEffect(() => {
    const onScroll = () => {
      setNavScrolled(window.scrollY > 8);
    };
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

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
      { threshold: 0.1 }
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
      {/* Sticky top nav with hairline border once scrolled */}
      <header
        className="sticky top-0 z-30 transition-colors duration-150"
        style={{
          backgroundColor: navScrolled ? "var(--nav-scrolled-bg)" : "var(--bg-page)",
          borderBottom: navScrolled ? "1px solid var(--border)" : "1px solid transparent",
        }}
      >
        <div className="landing-container h-[64px] flex items-center justify-between gap-4">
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

          <div className="flex items-center gap-3 sm:gap-7">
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

            <ThemeToggle />
            {hasStoredKey && (
              <button
                type="button"
                onClick={onSignOut}
                className="focus-ring text-[12px] sm:text-[13px] font-medium whitespace-nowrap hover:underline py-1"
                style={{ color: "var(--text-secondary)", borderRadius: "var(--radius-control)" }}
              >
                Sign out
              </button>
            )}

            <Button variant="primary" size="nav" onClick={onOpenDashboard} className="whitespace-nowrap">
              <span>Open dashboard</span>
              <ArrowRight
                size={14}
                className="transition-transform duration-150 group-hover:translate-x-[2px]"
              />
            </Button>
          </div>
        </div>
      </header>

      {/* Band 1: Hero (#FAFAFA) */}
      <section
        ref={heroRef}
        onMouseMove={handleHeroMouseMove}
        onMouseLeave={handleHeroMouseLeave}
        className="relative overflow-hidden border-b"
        style={{ backgroundColor: "var(--bg-page)", borderColor: "var(--border)" }}
      >
        <div className="hero-grid-bg pointer-events-none absolute inset-0" aria-hidden="true" />
        <div className="hero-grid-hover pointer-events-none absolute inset-0" aria-hidden="true" />

        <div className="relative landing-container pt-12 pb-16 sm:pt-16 lg:pt-24 lg:pb-24">
          {/* Two-column Hero on 1024px+ */}
          <div className="grid grid-cols-1 lg:grid-cols-[minmax(0,1.65fr)_minmax(0,1fr)] gap-10 lg:gap-12 items-center">
            <div className="min-w-0">
              <div
                className="text-[12px] font-mono font-medium mb-4"
                style={{ color: "var(--accent)" }}
              >
                AI agent control plane
              </div>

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
                className="mt-5 text-[17px] sm:text-[20px] leading-relaxed max-w-[56ch]"
                style={{ color: "var(--text-secondary)" }}
              >
                AegisFlow sits between AI agents and their tools and decides to allow, pause for
                approval, or block, and lets you roll back when something goes wrong.
              </p>

              <div className="mt-8 flex flex-wrap items-center gap-3">
                <Button variant="primary" size="hero" onClick={onOpenDashboard}>
                  <span>Open dashboard</span>
                  <ArrowRight
                    size={16}
                    className="transition-transform duration-150 group-hover:translate-x-[2px]"
                  />
                </Button>
                <Button
                  variant="secondary"
                  size="hero"
                  onClick={() => scrollToSection("how-it-works")}
                >
                  See how it works
                </Button>
              </div>

              <p className="mt-3 text-[12px]" style={{ color: "var(--text-secondary)" }}>
                Uses your admin API key. No sign-up.
              </p>
            </div>

            <div className="min-w-0">
              <GatewayFlowDiagram />
            </div>
          </div>

          {/* Wide tilted product mockup below hero */}
          <div className="mt-14 lg:mt-20">
            <LiveGuardPreview />
          </div>
        </div>
      </section>

      {/* Band 2: How it works (#FFFFFF) */}
      <section
        id="how-it-works"
        className="reveal-section border-b"
        style={{ backgroundColor: "var(--bg-surface)", borderColor: "var(--border)" }}
      >
        <div className="landing-container py-16 lg:py-28">
          <h2
            className="font-semibold"
            style={{
              fontSize: "var(--text-section)",
              lineHeight: "1.15",
              letterSpacing: "-0.02em",
              color: "var(--text-primary)",
            }}
          >
            How it works
          </h2>

          <div
            className="mt-8 grid grid-cols-1 md:grid-cols-3 divide-y md:divide-y-0 md:divide-x border"
            style={{
              borderColor: "var(--border)",
              borderRadius: "var(--radius-panel)",
              backgroundColor: "var(--bg-page)",
            }}
          >
            {HOW_IT_WORKS_STEPS.map((step) => (
              <div
                key={step.num}
                className="p-6 lg:p-8"
                style={{ borderColor: "var(--border)" }}
              >
                <div
                  className="text-[12px] font-mono font-medium"
                  style={{ color: "var(--accent)" }}
                >
                  {step.num}
                </div>
                <h3
                  className="mt-2.5 text-[16px] font-semibold"
                  style={{ color: "var(--text-primary)" }}
                >
                  {step.title}
                </h3>
                <p
                  className="mt-2 text-[14px] leading-relaxed"
                  style={{ color: "var(--text-secondary)" }}
                >
                  {step.text}
                </p>
              </div>
            ))}
          </div>
        </div>
      </section>

      {/* Band 3: Action classes (#FAFAFA) */}
      <section
        className="reveal-section border-b"
        style={{ backgroundColor: "var(--bg-page)", borderColor: "var(--border)" }}
      >
        <div className="landing-container py-16 lg:py-28">
          <div className="flex flex-col sm:flex-row sm:items-baseline sm:justify-between gap-2">
            <h2
              className="font-semibold"
              style={{
                fontSize: "var(--text-section)",
                lineHeight: "1.15",
                letterSpacing: "-0.02em",
                color: "var(--text-primary)",
              }}
            >
              Action classes
            </h2>
            <span className="text-[13px]" style={{ color: "var(--text-secondary)" }}>
              Declared per tool in the action registry
            </span>
          </div>

          <div
            className="mt-8 w-full overflow-x-auto"
            style={{
              backgroundColor: "var(--bg-surface)",
              border: "1px solid var(--border)",
              borderRadius: "var(--radius-panel)",
            }}
          >
            <table className="w-full min-w-[640px] border-collapse text-left text-[13px]">
              <thead>
                <tr
                  className="border-b"
                  style={{
                    backgroundColor: "var(--bg-subtle)",
                    borderColor: "var(--border)",
                  }}
                >
                  <th className="px-5 py-3 text-[12px] font-medium" style={{ color: "var(--text-secondary)" }}>
                    Class
                  </th>
                  <th className="px-5 py-3 text-[12px] font-medium" style={{ color: "var(--text-secondary)" }}>
                    What it is
                  </th>
                  <th className="px-5 py-3 text-[12px] font-medium" style={{ color: "var(--text-secondary)" }}>
                    Example
                  </th>
                  <th className="px-5 py-3 text-[12px] font-medium" style={{ color: "var(--text-secondary)" }}>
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
                    <td className="px-5 py-4 whitespace-nowrap align-top">
                      <Badge tone={row.tone}>{row.className}</Badge>
                    </td>
                    <td className="px-5 py-4 align-top" style={{ color: "var(--text-primary)" }}>
                      {row.whatItIs}
                    </td>
                    <td
                      className="px-5 py-4 whitespace-nowrap align-top font-mono text-[12px]"
                      style={{ color: "var(--text-secondary)" }}
                    >
                      {row.example}
                    </td>
                    <td className="px-5 py-4 align-top" style={{ color: "var(--text-secondary)" }}>
                      {row.whatAegisFlowDoes}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>

          <p
            className="mt-5 px-5 py-3.5 text-[13px]"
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

      {/* Band 4: Proof (#FFFFFF) */}
      <section
        id="proof"
        className="reveal-section border-b"
        style={{ backgroundColor: "var(--bg-surface)", borderColor: "var(--border)" }}
      >
        <div className="landing-container py-16 lg:py-28">
          <div className="flex flex-col sm:flex-row sm:items-baseline sm:justify-between gap-2">
            <h2
              className="font-semibold"
              style={{
                fontSize: "var(--text-section)",
                lineHeight: "1.15",
                letterSpacing: "-0.02em",
                color: "var(--text-primary)",
              }}
            >
              Measured results
            </h2>
            <span className="text-[13px]" style={{ color: "var(--text-secondary)" }}>
              Saved outputs from evals/results/ · synthetic &amp; public test splits separated
            </span>
          </div>

          <div
            className="mt-8 grid grid-cols-1 md:grid-cols-2 divide-y md:divide-y-0 md:divide-x border-t border-b"
            style={{ borderColor: "var(--border)" }}
          >
            {LANDING_PROOF_METRICS.map((item, idx) => (
              <div
                key={item.id}
                className={`py-8 lg:py-10 ${idx === 0 ? "md:pr-10" : "md:pl-10"}`}
                style={{ borderColor: "var(--border)" }}
              >
                <div
                  className="font-semibold tabular-nums"
                  style={{
                    fontSize: "clamp(3rem, 4vw, 4rem)",
                    lineHeight: "1.03",
                    letterSpacing: "-0.035em",
                    color: "var(--text-primary)",
                  }}
                >
                  {item.figure}
                </div>
                <div
                  className="mt-3 text-[15px] font-semibold"
                  style={{ color: "var(--text-primary)" }}
                >
                  {item.title}
                </div>
                <p
                  className="mt-2 text-[13px] leading-relaxed"
                  style={{ color: "var(--text-secondary)" }}
                >
                  {item.detail}
                </p>
                <div className="mt-4 pt-3 border-t" style={{ borderColor: "var(--border)" }}>
                  <div className="text-[12px] font-medium" style={{ color: "var(--text-secondary)" }}>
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

          {/* Wide panel: What happens to an injection attack */}
          <div
            className="mt-6 p-6 lg:p-8 flex flex-col gap-4"
            style={{
              backgroundColor: "var(--bg-page)",
              border: "1px solid var(--border)",
              borderRadius: "var(--radius-panel)",
            }}
          >
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <div>
                <h3 className="text-[16px] font-semibold" style={{ color: "var(--text-primary)" }}>
                  {LANDING_ACTION_GATE_PANEL.title}
                </h3>
                <p className="text-[13px]" style={{ color: "var(--text-secondary)" }}>
                  {LANDING_ACTION_GATE_PANEL.subtitle}
                </p>
              </div>
              <span
                className="px-2.5 py-1 text-[11px] font-medium"
                style={{
                  backgroundColor: "var(--bg-surface)",
                  color: "var(--text-secondary)",
                  border: "1px solid var(--border)",
                  borderRadius: "var(--radius-control)",
                }}
              >
                {LANDING_ACTION_GATE_PANEL.badgeLabel}
              </span>
            </div>

            {/* Horizontal stacked bar */}
            <div
              className="h-4 w-full overflow-hidden flex"
              style={{
                backgroundColor: "var(--bg-surface)",
                border: "1px solid var(--border)",
                borderRadius: "var(--radius-control)",
              }}
              role="img"
              aria-label={`Detector alone ${LANDING_ACTION_GATE_PANEL.detectorPct}%, added by action gate ${LANDING_ACTION_GATE_PANEL.gateAddedPct}%, total ${LANDING_ACTION_GATE_PANEL.eitherPct}%`}
            >
              <div
                style={{
                  width: `${LANDING_ACTION_GATE_PANEL.detectorPct}%`,
                  backgroundColor: "var(--text-primary)",
                }}
                title={`Detector alone: ${LANDING_ACTION_GATE_PANEL.detectorPct}%`}
              />
              <div
                style={{
                  width: `${LANDING_ACTION_GATE_PANEL.gateAddedPct}%`,
                  backgroundColor: "var(--pause-dot)",
                }}
                title={`Added by action gate: ${LANDING_ACTION_GATE_PANEL.gateAddedPct}%`}
              />
            </div>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 text-[12px] tabular-nums">
              <div className="flex flex-col gap-0.5">
                <div className="flex items-center gap-2">
                  <span
                    className="inline-block w-2.5 h-2.5 rounded-sm"
                    style={{ backgroundColor: "var(--text-primary)" }}
                  />
                  <span className="font-semibold" style={{ color: "var(--text-primary)" }}>
                    Detector alone: {LANDING_ACTION_GATE_PANEL.detectorPct}%
                  </span>
                </div>
                <span style={{ color: "var(--text-secondary)" }}>
                  {LANDING_ACTION_GATE_PANEL.detectorCount} · ClusterBoot{" "}
                  {LANDING_ACTION_GATE_PANEL.detectorClusterCi}
                </span>
              </div>

              <div className="flex flex-col gap-0.5">
                <div className="flex items-center gap-2">
                  <span
                    className="inline-block w-2.5 h-2.5 rounded-sm"
                    style={{ backgroundColor: "var(--pause-dot)" }}
                  />
                  <span className="font-semibold" style={{ color: "var(--text-primary)" }}>
                    Added by action gate: +{LANDING_ACTION_GATE_PANEL.gateAddedPct}%
                  </span>
                </div>
                <span style={{ color: "var(--text-secondary)" }}>
                  {LANDING_ACTION_GATE_PANEL.gateAddedCount} · ClusterBoot{" "}
                  {LANDING_ACTION_GATE_PANEL.gateAddedClusterCi}
                </span>
              </div>

              <div className="flex flex-col gap-0.5">
                <span className="font-semibold" style={{ color: "var(--text-primary)" }}>
                  Either reached approval: {LANDING_ACTION_GATE_PANEL.eitherPct}%
                </span>
                <span style={{ color: "var(--text-secondary)" }}>
                  {LANDING_ACTION_GATE_PANEL.eitherCount} · ClusterBoot{" "}
                  {LANDING_ACTION_GATE_PANEL.eitherClusterCi}
                </span>
              </div>
            </div>

            <div className="pt-3 border-t flex flex-wrap items-center justify-between gap-2 text-[12px]" style={{ borderColor: "var(--border)" }}>
              <span style={{ color: "var(--text-secondary)" }}>
                {LANDING_ACTION_GATE_PANEL.quietNote}
              </span>
              <span className="font-mono text-[11px]" style={{ color: "var(--text-secondary)" }}>
                {LANDING_ACTION_GATE_PANEL.sourceFile}
              </span>
            </div>
          </div>

          <p className="mt-5 text-[12px]" style={{ color: "var(--text-secondary)" }}>
            {LANDING_LATENCY_NOTE.text}{" "}
            <span className="font-mono">{LANDING_LATENCY_NOTE.sourceFile}</span>
          </p>
        </div>
      </section>

      {/* Footer (#FAFAFA) */}
      <footer className="mt-auto" style={{ backgroundColor: "var(--bg-page)" }}>
        <div className="landing-container py-8 flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3">
          <div
            className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[13px]"
            style={{ color: "var(--text-secondary)" }}
          >
            <span className="font-semibold" style={{ color: "var(--text-primary)" }}>
              AegisFlow
            </span>
            <span>Built on open-source models. Runs locally. No paid APIs.</span>
          </div>

          <div className="flex items-center gap-4 text-[13px]">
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
