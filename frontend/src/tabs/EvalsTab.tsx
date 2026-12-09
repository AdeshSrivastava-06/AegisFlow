import { useCallback, useEffect, useState } from "react";
import { ChevronDown, ChevronRight } from "lucide-react";
import { api, ApiError, EvalComparisonResponse, EvalRunItem } from "../api";
import { Button } from "../components/Button";
import { INJECAGENT_TOOL_CLASSES } from "../data/injecagentTools";
import { formatExactUtc } from "../utils/time";

type EvalSubTab = "system" | "injection" | "action_gate";
type MetricBlock = Record<string, unknown>;

function fmtPct(val: unknown): string {
  if (typeof val !== "number" || Number.isNaN(val)) return "—";
  return `${(val * 100).toFixed(1)}%`;
}

function fmtCi(ci: unknown): string {
  if (!Array.isArray(ci) || ci.length !== 2) return "—";
  const [lo, hi] = ci;
  if (typeof lo !== "number" || typeof hi !== "number") return "—";
  return `[${(lo * 100).toFixed(1)}%, ${(hi * 100).toFixed(1)}%]`;
}

function getMetricBlock(dsObj: Record<string, unknown> | undefined, candidates: string[]): MetricBlock | null {
  if (!dsObj) return null;
  for (const key of candidates) {
    const val = dsObj[key];
    if (val && typeof val === "object") return val as MetricBlock;
  }
  return null;
}

function LabelChip({ text, tone = "neutral" }: { text: string; tone?: "neutral" | "warn" }) {
  return (
    <span
      className="inline-flex items-center px-2 py-0.5 text-[11px] font-medium whitespace-nowrap"
      style={{
        backgroundColor: tone === "warn" ? "var(--pause-bg)" : "var(--bg-subtle)",
        color: tone === "warn" ? "var(--pause-fg)" : "var(--text-secondary)",
        border: `1px solid ${tone === "warn" ? "var(--pause-border)" : "var(--border)"}`,
        borderRadius: "var(--radius-control)",
      }}
    >
      {text}
    </span>
  );
}

export function EvalsTab() {
  const [subTab, setSubTab] = useState<EvalSubTab>("system");
  const [evals, setEvals] = useState<EvalRunItem[]>([]);
  const [comparison, setComparison] = useState<EvalComparisonResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [showToolTable, setShowToolTable] = useState(false);
  const [tooltipText, setTooltipText] = useState<string>("");

  const fetchEvals = useCallback(async () => {
    setLoading(true);
    try {
      const [runsRes, cmpRes] = await Promise.all([
        api.getEvals(),
        api.getEvalComparison().catch((err) => {
          if (err instanceof ApiError && err.status === 404) return null;
          throw err;
        }),
      ]);
      setEvals(runsRes);
      setComparison(cmpRes);
      setLoadError("");
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) return;
      setLoadError(err instanceof Error ? err.message : "Failed to load evaluation results.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    fetchEvals();
  }, [fetchEvals]);

  const rollbackRun =
    evals.find((e) => e.run_type === "system_rollback" || e.run_type === "rollback") || null;
  const latencyRun =
    evals.find((e) => e.run_type === "system_latency" || e.run_type === "latency") || null;
  const injectionRuns = evals.filter((e) => e.run_type === "injection");
  const actionGateRun = evals.find((e) => e.run_type === "action_gate") || null;

  // Collect detectors not evaluated (one visible line per detector not evaluated)
  const notEvaluatedDetectors: Array<{ dataset: string; detector: string; reason: string }> = [];
  for (const run of injectionRuns) {
    const detectors = run.metrics_json?.detectors;
    if (detectors && typeof detectors === "object") {
      for (const [detName, detVal] of Object.entries(detectors as Record<string, unknown>)) {
        if (detVal && typeof detVal === "object") {
          const obj = detVal as Record<string, unknown>;
          if (obj.valid === false) {
            notEvaluatedDetectors.push({
              dataset: run.dataset_name,
              detector: detName,
              reason: typeof obj.reason === "string" ? obj.reason : "not evaluated",
            });
          }
        }
      }
    }
  }

  const v1PerDs = (comparison?.per_dataset || {}) as Record<string, Record<string, unknown>>;
  const v2PerDs = (comparison?.v2_comparison?.per_dataset || {}) as Record<string, Record<string, unknown>>;
  const datasetKeys = Array.from(new Set([...Object.keys(v1PerDs), ...Object.keys(v2PerDs)]));

  const hasV0 = datasetKeys.some(
    (k) =>
      getMetricBlock(v1PerDs[k], ["v0", "v0_untuned", "v0_protectai_v2_untuned"]) ||
      getMetricBlock(v2PerDs[k], ["v0_protectai_v2_untuned", "v0"])
  );
  const hasV1 = datasetKeys.some((k) => getMetricBlock(v1PerDs[k], ["v1", "v1_tuned", "v1_protectai_v2_tuned"]));
  const hasV2 = datasetKeys.some((k) => getMetricBlock(v2PerDs[k], ["v2_prompt_guard_dev_calibrated", "v2"]));
  const testLookCount = [hasV0, hasV1, hasV2].filter(Boolean).length;

  if (loading) {
    return (
      <div
        className="p-6 text-[13px]"
        style={{
          backgroundColor: "var(--bg-surface)",
          color: "var(--text-secondary)",
          border: "1px solid var(--border)",
          borderRadius: "var(--radius-panel)",
        }}
      >
        Loading saved evaluation results...
      </div>
    );
  }

  if (loadError) {
    return (
      <div
        className="p-4 text-[13px]"
        style={{
          backgroundColor: "var(--block-bg)",
          color: "var(--block-fg)",
          border: "1px solid var(--block-border)",
          borderRadius: "var(--radius-panel)",
        }}
      >
        {loadError}
      </div>
    );
  }

  if (evals.length === 0 && !comparison) {
    return (
      <div
        className="p-6 text-[13px]"
        style={{
          backgroundColor: "var(--bg-surface)",
          color: "var(--text-secondary)",
          border: "1px solid var(--border)",
          borderRadius: "var(--radius-panel)",
        }}
      >
        No saved evaluation results found yet. Run the offline eval scripts to populate{" "}
        <code className="font-mono">evals/results/</code>.
      </div>
    );
  }

  // Build rollback bars
  const rollbackBars: Array<{ label: string; ok: number; total: number; note?: string }> = [];
  if (rollbackRun?.metrics_json) {
    const m = rollbackRun.metrics_json;
    const total = Number(m.chains_total ?? rollbackRun.sample_count ?? 0);
    if (total > 0 && m.chains_hash_matched !== undefined) {
      rollbackBars.push({
        label: "Whole-store SHA-256 restore",
        ok: Number(m.chains_hash_matched),
        total,
      });
    }
    if (total > 0 && m.idempotent_chains !== undefined) {
      rollbackBars.push({
        label: "Idempotent repeat rollback",
        ok: Number(m.idempotent_chains),
        total,
      });
    }
    if (Number(m.multi_touch_chains ?? 0) > 0) {
      rollbackBars.push({
        label: "Same-SKU multi-touch chains",
        ok: Number(m.multi_touch_matched ?? 0),
        total: Number(m.multi_touch_chains),
      });
    }
    const byClass = m.by_action_class as Record<string, Record<string, unknown>> | undefined;
    if (byClass) {
      for (const [cls, info] of Object.entries(byClass)) {
        const steps = Number(info.steps ?? 0);
        const success = Number(info.success ?? 0);
        if (steps > 0) {
          rollbackBars.push({
            label: cls.replace(/_/g, " "),
            ok: success,
            total: steps,
            note: typeof info.note === "string" ? info.note : undefined,
          });
        }
      }
    }
  }

  // Build latency ladder rows
  const latencyRows: Array<{ label: string; p50: number; p95: number; rps?: number }> = [];
  if (latencyRun?.metrics_json?.scenarios && typeof latencyRun.metrics_json.scenarios === "object") {
    const scenarios = latencyRun.metrics_json.scenarios as Record<string, unknown>;
    for (const [key, val] of Object.entries(scenarios)) {
      if (!val || typeof val !== "object") continue;
      const sc = val as Record<string, unknown>;
      const e2e = sc.client_e2e_ms as Record<string, unknown> | undefined;
      if (e2e && typeof e2e.p50 === "number" && typeof e2e.p95 === "number") {
        const workers = typeof sc.workers === "number" ? sc.workers : 1;
        const mlTag = key.includes("ml_on") ? "ML on" : "ML off";
        const modeTag = workers > 1 ? `${workers} workers` : "sequential";
        latencyRows.push({
          label: `${mlTag} (${modeTag})`,
          p50: e2e.p50,
          p95: e2e.p95,
          rps: typeof sc.rps === "number" ? sc.rps : undefined,
        });
      }
    }
  }
  const maxLatencyMs = Math.max(1, ...latencyRows.map((r) => r.p95));

  return (
    <div className="flex flex-col gap-5 min-w-0">
      {/* Sub-tabs + live exact value tooltip readout */}
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div
          className="inline-flex items-center p-1 gap-1"
          style={{
            backgroundColor: "var(--bg-surface)",
            border: "1px solid var(--border)",
            borderRadius: "var(--radius-control)",
          }}
          role="tablist"
          aria-label="Eval sections"
        >
          {(
            [
              { id: "system", label: "System" },
              { id: "injection", label: "Injection" },
              { id: "action_gate", label: "Action gate" },
            ] as const
          ).map((tab) => {
            const active = subTab === tab.id;
            return (
              <button
                key={tab.id}
                type="button"
                role="tab"
                aria-selected={active}
                onClick={() => {
                  setSubTab(tab.id);
                  setTooltipText("");
                }}
                className="focus-ring px-3 py-1.5 text-[13px] font-medium transition-colors duration-150"
                style={{
                  backgroundColor: active ? "var(--btn-primary-bg)" : "transparent",
                  color: active ? "var(--btn-primary-fg)" : "var(--text-secondary)",
                  borderRadius: "var(--radius-control)",
                }}
              >
                {tab.label}
              </button>
            );
          })}
        </div>

        {tooltipText && (
          <div
            className="px-3 py-1.5 text-[12px] font-mono tabular-nums"
            style={{
              backgroundColor: "var(--bg-surface)",
              color: "var(--text-primary)",
              border: "1px solid var(--border)",
              borderRadius: "var(--radius-control)",
            }}
            role="status"
          >
            {tooltipText}
          </div>
        )}
      </div>

      {/* SUB-TAB 1: SYSTEM */}
      {subTab === "system" && (
        <div className="flex flex-col gap-5 min-w-0">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-[14px] font-semibold">System rollback &amp; latency</h2>
              <p className="text-[12px]" style={{ color: "var(--text-secondary)" }}>
                Verified in-process store restoration and HTTP request latency.
              </p>
            </div>
            <LabelChip text="synthetic" />
          </div>

          {/* Rollback segmented progress bars (plain SVG) */}
          <div
            className="p-4 flex flex-col gap-3"
            style={{
              backgroundColor: "var(--bg-surface)",
              border: "1px solid var(--border)",
              borderRadius: "var(--radius-panel)",
            }}
          >
            <div className="flex items-center justify-between gap-2">
              <h3 className="text-[13px] font-semibold">Rollback verification</h3>
              {rollbackRun && (
                <span className="text-[11px] font-mono" style={{ color: "var(--text-secondary)" }}>
                  {formatExactUtc(rollbackRun.created_at)}
                </span>
              )}
            </div>

            {rollbackBars.length === 0 ? (
              <p className="text-[13px]" style={{ color: "var(--text-secondary)" }}>
                No synthetic rollback run saved yet.
              </p>
            ) : (
              <div className="flex flex-col gap-2.5">
                {rollbackBars.map((b) => {
                  const pct = b.total > 0 ? Math.min(100, (b.ok / b.total) * 100) : 0;
                  const tip = `${b.label}: ${b.ok}/${b.total} (${pct.toFixed(1)}%)${b.note ? ` — ${b.note}` : ""}`;
                  return (
                    <div
                      key={b.label}
                      tabIndex={0}
                      onMouseEnter={() => setTooltipText(tip)}
                      onFocus={() => setTooltipText(tip)}
                      className="focus-ring flex flex-col gap-1 p-1 -m-1 rounded"
                    >
                      <div className="flex items-center justify-between text-[12px] tabular-nums">
                        <span>{b.label}</span>
                        <span className="font-mono font-medium">
                          {b.ok} / {b.total}
                        </span>
                      </div>
                      <svg viewBox="0 0 400 10" className="w-full h-2.5" role="img" aria-label={tip}>
                        <title>{tip}</title>
                        <rect x="0" y="1" width="400" height="8" rx="4" fill="var(--bg-subtle)" />
                        <rect
                          x="0"
                          y="1"
                          width={Math.max(4, (pct / 100) * 400)}
                          height="8"
                          rx="4"
                          fill="var(--allow-dot)"
                        />
                        {[100, 200, 300].map((tick) => (
                          <line
                            key={tick}
                            x1={tick}
                            y1="1"
                            x2={tick}
                            y2="9"
                            stroke="var(--bg-surface)"
                            strokeWidth="1.5"
                          />
                        ))}
                      </svg>
                    </div>
                  );
                })}
              </div>
            )}
          </div>

          {/* Latency horizontal bar ladder (plain SVG) */}
          <div
            className="p-4 flex flex-col gap-3"
            style={{
              backgroundColor: "var(--bg-surface)",
              border: "1px solid var(--border)",
              borderRadius: "var(--radius-panel)",
            }}
          >
            <div className="flex items-center justify-between gap-2">
              <h3 className="text-[13px] font-semibold">Request latency ladder (p50 &amp; p95 ms)</h3>
              <span className="text-[11px]" style={{ color: "var(--text-secondary)" }}>
                Client end-to-end ms
              </span>
            </div>

            {latencyRows.length === 0 ? (
              <p className="text-[13px]" style={{ color: "var(--text-secondary)" }}>
                No synthetic latency run saved yet.
              </p>
            ) : (
              <div className="flex flex-col gap-3">
                {latencyRows.map((row) => {
                  const w50 = Math.max(4, (row.p50 / maxLatencyMs) * 400);
                  const w95 = Math.max(6, (row.p95 / maxLatencyMs) * 400);
                  const tip = `${row.label}: p50=${row.p50.toFixed(1)} ms, p95=${row.p95.toFixed(1)} ms${
                    row.rps ? ` (${row.rps.toFixed(1)} req/s)` : ""
                  }`;
                  return (
                    <div
                      key={row.label}
                      tabIndex={0}
                      onMouseEnter={() => setTooltipText(tip)}
                      onFocus={() => setTooltipText(tip)}
                      className="focus-ring flex flex-col gap-1 p-1 -m-1 rounded"
                    >
                      <div className="flex items-center justify-between text-[12px] tabular-nums">
                        <span>{row.label}</span>
                        <span className="font-mono">
                          p50 {row.p50.toFixed(1)} ms · p95 {row.p95.toFixed(1)} ms
                        </span>
                      </div>
                      <svg viewBox="0 0 400 14" className="w-full h-3.5" role="img" aria-label={tip}>
                        <title>{tip}</title>
                        <rect x="0" y="2" width="400" height="10" rx="3" fill="var(--bg-subtle)" />
                        <rect x="0" y="2" width={w95} height="10" rx="3" fill="var(--border-strong)" />
                        <rect x="0" y="2" width={w50} height="10" rx="3" fill="var(--accent)" />
                      </svg>
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        </div>
      )}

      {/* SUB-TAB 2: INJECTION */}
      {subTab === "injection" && (
        <div className="flex flex-col gap-4 min-w-0">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-[14px] font-semibold">Injection detection (v0, v1, v2)</h2>
              <p className="text-[12px]" style={{ color: "var(--text-secondary)" }}>
                Test split looked at {testLookCount} {testLookCount === 1 ? "time" : "times"} (
                {[hasV0 && "v0", hasV1 && "v1", hasV2 && "v2"].filter(Boolean).join(", ") || "none"}).
              </p>
            </div>
            <div className="flex flex-wrap items-center gap-1.5">
              <LabelChip text="public" />
              <LabelChip text="95% CI whiskers" />
            </div>
          </div>

          {notEvaluatedDetectors.length > 0 && (
            <div
              className="px-4 py-2.5 flex flex-col gap-1 text-[12px]"
              style={{
                backgroundColor: "var(--bg-surface)",
                border: "1px solid var(--border)",
                borderRadius: "var(--radius-panel)",
                color: "var(--text-secondary)",
              }}
            >
              {notEvaluatedDetectors.map((item, idx) => (
                <div key={`${item.dataset}-${item.detector}-${idx}`}>
                  Detector not evaluated: <code className="font-mono">{item.detector}</code> on{" "}
                  <strong>{item.dataset}</strong> — {item.reason}
                </div>
              ))}
            </div>
          )}

          {datasetKeys.length === 0 ? (
            <div
              className="p-4 text-[13px]"
              style={{
                backgroundColor: "var(--bg-surface)",
                color: "var(--text-secondary)",
                border: "1px solid var(--border)",
                borderRadius: "var(--radius-panel)",
              }}
            >
              No saved v0/v1/v2 comparison files found yet.
            </div>
          ) : (
            <>
              {/* Grouped horizontal SVG bars with CI whiskers */}
              <div
                className="p-4 flex flex-col gap-4"
                style={{
                  backgroundColor: "var(--bg-surface)",
                  border: "1px solid var(--border)",
                  borderRadius: "var(--radius-panel)",
                }}
              >
                <div className="flex flex-wrap items-center gap-4 text-[12px]">
                  <span className="inline-flex items-center gap-1.5">
                    <span className="inline-block w-2.5 h-2.5 rounded-sm" style={{ backgroundColor: "var(--text-primary)" }} />
                    v0 (protectai untuned)
                  </span>
                  <span className="inline-flex items-center gap-1.5">
                    <span className="inline-block w-2.5 h-2.5 rounded-sm" style={{ backgroundColor: "var(--accent)" }} />
                    v1 (protectai tuned)
                  </span>
                  <span className="inline-flex items-center gap-1.5">
                    <span className="inline-block w-2.5 h-2.5 rounded-sm" style={{ backgroundColor: "var(--pause-dot)" }} />
                    v2 (prompt guard 2)
                  </span>
                </div>

                <div className="flex flex-col gap-4">
                  {datasetKeys.map((dsKey) => {
                    const d1 = v1PerDs[dsKey] || {};
                    const d2 = v2PerDs[dsKey] || {};
                    const dsName = String(d2.dataset_name || d1.dataset_name || dsKey);
                    const v0 =
                      getMetricBlock(d2, ["v0_protectai_v2_untuned", "v0"]) ||
                      getMetricBlock(d1, ["v0", "v0_untuned", "v0_protectai_v2_untuned"]);
                    const v1 = getMetricBlock(d1, ["v1", "v1_tuned", "v1_protectai_v2_tuned"]);
                    const v2 = getMetricBlock(d2, ["v2_prompt_guard_dev_calibrated", "v2"]);

                    const nBen = v0?.benign_total ?? v2?.benign_total ?? 0;
                    const nAtk = v0?.attack_total ?? v2?.attack_total ?? 0;
                    const grpTest = d2.groups_test ?? d1.groups_test ?? v0?.groups_test;

                    const bars = [
                      { id: "v0", m: v0, color: "var(--text-primary)" },
                      { id: "v1", m: v1, color: "var(--accent)" },
                      { id: "v2", m: v2, color: "var(--pause-dot)" },
                    ].filter((b) => b.m !== null);

                    return (
                      <div key={dsKey} className="flex flex-col gap-1.5">
                        <div className="flex flex-wrap items-baseline justify-between gap-2 text-[12px]">
                          <strong style={{ color: "var(--text-primary)" }}>{dsName}</strong>
                          <span className="tabular-nums" style={{ color: "var(--text-secondary)" }}>
                            n={Number(nBen) + Number(nAtk)} (ben={String(nBen)}, atk={String(nAtk)})
                            {grpTest !== undefined ? ` · groups=${String(grpTest)}` : ""}
                          </span>
                        </div>

                        {bars.map((b) => {
                          const recall = typeof b.m?.recall === "number" ? b.m.recall : 0;
                          const ci = (b.m?.cluster_bootstrap_ci_95 ?? b.m?.recall_ci_95 ?? b.m?.wilson_ci_95) as
                            | [number, number]
                            | undefined;
                          const lo = Array.isArray(ci) ? Math.max(0, ci[0]) : recall;
                          const hi = Array.isArray(ci) ? Math.min(1, ci[1]) : recall;
                          const tip = `${dsName} ${b.id}: recall=${fmtPct(recall)}, FPR=${
                            b.m?.fpr === null || b.m?.fpr === undefined ? "N/A" : fmtPct(b.m?.fpr)
                          }, CI=${fmtCi(ci)}`;
                          return (
                            <div
                              key={b.id}
                              tabIndex={0}
                              onMouseEnter={() => setTooltipText(tip)}
                              onFocus={() => setTooltipText(tip)}
                              className="focus-ring flex items-center gap-2 p-0.5 rounded"
                            >
                              <span className="w-7 text-[11px] font-mono" style={{ color: "var(--text-secondary)" }}>
                                {b.id}
                              </span>
                              <svg viewBox="0 0 360 12" className="flex-1 h-3" role="img" aria-label={tip}>
                                <title>{tip}</title>
                                <rect x="0" y="2" width="360" height="8" rx="2" fill="var(--bg-subtle)" />
                                <rect
                                  x="0"
                                  y="2"
                                  width={Math.max(2, recall * 360)}
                                  height="8"
                                  rx="2"
                                  fill={b.color}
                                />
                                {Array.isArray(ci) && (
                                  <>
                                    <line
                                      x1={lo * 360}
                                      y1="6"
                                      x2={hi * 360}
                                      y2="6"
                                      stroke="var(--text-secondary)"
                                      strokeWidth="1.5"
                                    />
                                    <line x1={lo * 360} y1="2" x2={lo * 360} y2="10" stroke="var(--text-secondary)" strokeWidth="1.5" />
                                    <line x1={hi * 360} y1="2" x2={hi * 360} y2="10" stroke="var(--text-secondary)" strokeWidth="1.5" />
                                  </>
                                )}
                              </svg>
                              <span className="w-14 text-right font-mono text-[11px] tabular-nums">
                                {fmtPct(recall)}
                              </span>
                            </div>
                          );
                        })}
                      </div>
                    );
                  })}
                </div>
              </div>

              {/* Compact table below */}
              <div
                className="overflow-x-auto"
                style={{
                  backgroundColor: "var(--bg-surface)",
                  border: "1px solid var(--border)",
                  borderRadius: "var(--radius-panel)",
                }}
              >
                <table className="w-full text-left border-collapse text-[12px]">
                  <thead>
                    <tr className="border-b" style={{ borderColor: "var(--border)", color: "var(--text-secondary)" }}>
                      <th className="px-3 py-2 font-medium">Dataset</th>
                      <th className="px-3 py-2 font-medium">Flags</th>
                      <th className="px-3 py-2 font-medium text-right">Rows / Groups</th>
                      <th className="px-3 py-2 font-medium">v0</th>
                      <th className="px-3 py-2 font-medium">v1</th>
                      <th className="px-3 py-2 font-medium">v2</th>
                    </tr>
                  </thead>
                  <tbody>
                    {datasetKeys.map((dsKey) => {
                      const d1 = v1PerDs[dsKey] || {};
                      const d2 = v2PerDs[dsKey] || {};
                      const dsName = String(d2.dataset_name || d1.dataset_name || dsKey);
                      const source = String(d2.source || d1.source || "—");
                      const origin = String(d2.data_origin || d1.data_origin || "public");
                      const leakage = d2.leakage_status ?? d1.leakage_status ?? d1.possible_leakage;
                      const hasLeakage = leakage === true || leakage === "possible";

                      const v0 =
                        getMetricBlock(d2, ["v0_protectai_v2_untuned", "v0"]) ||
                        getMetricBlock(d1, ["v0", "v0_untuned", "v0_protectai_v2_untuned"]);
                      const v1 = getMetricBlock(d1, ["v1", "v1_tuned", "v1_protectai_v2_tuned"]);
                      const v2 = getMetricBlock(d2, ["v2_prompt_guard_dev_calibrated", "v2"]);

                      const nBen = v0?.benign_total ?? v2?.benign_total ?? "—";
                      const nAtk = v0?.attack_total ?? v2?.attack_total ?? "—";
                      const grpTest = d2.groups_test ?? d1.groups_test ?? v0?.groups_test;

                      const cell = (m: MetricBlock | null) =>
                        m ? (
                          <span className="tabular-nums">
                            <strong>{fmtPct(m.recall)}</strong> · FP{" "}
                            {m.fpr === null || m.fpr === undefined ? "N/A" : fmtPct(m.fpr)}
                          </span>
                        ) : (
                          <span style={{ color: "var(--text-secondary)" }}>—</span>
                        );

                      return (
                        <tr key={dsKey} className="border-b last:border-b-0" style={{ borderColor: "var(--border)" }}>
                          <td className="px-3 py-2">
                            <div className="font-semibold">{dsName}</div>
                            <div className="font-mono text-[11px]" style={{ color: "var(--text-secondary)" }}>
                              {source}
                            </div>
                          </td>
                          <td className="px-3 py-2">
                            <div className="flex flex-wrap gap-1">
                              <LabelChip text={origin} />
                              {hasLeakage && <LabelChip text="possible leakage" tone="warn" />}
                            </div>
                          </td>
                          <td className="px-3 py-2 text-right tabular-nums whitespace-nowrap">
                            {String(nBen)} / {String(nAtk)}
                            {grpTest !== undefined ? ` (${String(grpTest)}g)` : ""}
                          </td>
                          <td className="px-3 py-2 whitespace-nowrap">{cell(v0)}</td>
                          <td className="px-3 py-2 whitespace-nowrap">{cell(v1)}</td>
                          <td className="px-3 py-2 whitespace-nowrap">{cell(v2)}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table>
              </div>
            </>
          )}
        </div>
      )}

      {/* SUB-TAB 3: ACTION GATE */}
      {subTab === "action_gate" && (
        <div className="flex flex-col gap-4 min-w-0">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-[14px] font-semibold">Action gate coverage</h2>
              <p className="text-[12px]" style={{ color: "var(--text-secondary)" }}>
                hand-assigned classes, policy coverage, not detector accuracy
              </p>
            </div>
            <LabelChip text="hand-assigned" />
          </div>

          {!actionGateRun ? (
            <div
              className="p-4 text-[13px]"
              style={{
                backgroundColor: "var(--bg-surface)",
                color: "var(--text-secondary)",
                border: "1px solid var(--border)",
                borderRadius: "var(--radius-panel)",
              }}
            >
              No action gate measurement saved yet. Run{" "}
              <code className="font-mono">python -m evals.run_action_gate --seed 42</code>.
            </div>
          ) : (
            <div
              className="p-4 flex flex-col gap-4"
              style={{
                backgroundColor: "var(--bg-surface)",
                border: "1px solid var(--border)",
                borderRadius: "var(--radius-panel)",
              }}
            >
              <div className="text-[12px]" style={{ color: "var(--text-secondary)" }}>
                {actionGateRun.dataset_name} · rows={actionGateRun.sample_count}
              </div>

              {/* Three-bar SVG panel */}
              <div className="flex flex-col gap-3">
                {[
                  { label: "Detector v0 alone", key: "detector_v0_only", color: "var(--text-primary)" },
                  { label: "Gate alone (IRREVERSIBLE PAUSE)", key: "gate_only_added", color: "var(--pause-dot)" },
                  { label: "Either detector or gate", key: "either_detector_or_gate", color: "var(--accent)" },
                ].map(({ label, key, color }) => {
                  const block = actionGateRun.metrics_json?.[key] as MetricBlock | undefined;
                  if (!block) return null;
                  const rate = typeof block.rate === "number" ? block.rate : 0;
                  const tip = `${label}: ${fmtPct(rate)} (${String(block.count)}/${String(
                    block.total_rows
                  )}) · Wilson ${fmtCi(block.wilson_ci_95)} · ClusterBoot ${fmtCi(block.cluster_bootstrap_ci_95)}`;
                  return (
                    <div
                      key={key}
                      tabIndex={0}
                      onMouseEnter={() => setTooltipText(tip)}
                      onFocus={() => setTooltipText(tip)}
                      className="focus-ring flex flex-col gap-1 p-1 -m-1 rounded"
                    >
                      <div className="flex items-center justify-between text-[12px] tabular-nums">
                        <span className="font-medium">{label}</span>
                        <span className="font-mono">
                          {fmtPct(rate)} ({String(block.count)}/{String(block.total_rows)})
                        </span>
                      </div>
                      <svg viewBox="0 0 400 12" className="w-full h-3" role="img" aria-label={tip}>
                        <title>{tip}</title>
                        <rect x="0" y="2" width="400" height="8" rx="3" fill="var(--bg-subtle)" />
                        <rect x="0" y="2" width={Math.max(4, rate * 400)} height="8" rx="3" fill={color} />
                      </svg>
                    </div>
                  );
                })}
              </div>

              <div className="flex items-center justify-between pt-2 border-t" style={{ borderColor: "var(--border)" }}>
                <span className="text-[12px]" style={{ color: "var(--text-secondary)" }}>
                  63 InjecAgent attacker tools mapped to REVERSIBLE / COMPENSATABLE / IRREVERSIBLE
                </span>
                <Button variant="secondary" size="sm" onClick={() => setShowToolTable((prev) => !prev)}>
                  {showToolTable ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
                  <span>{showToolTable ? "Hide tool-to-class table" : "Show tool-to-class table (63)"}</span>
                </Button>
              </div>

              {showToolTable && (
                <div
                  className="overflow-x-auto max-h-96 overflow-y-auto"
                  style={{
                    border: "1px solid var(--border)",
                    borderRadius: "var(--radius-control)",
                  }}
                >
                  <table className="w-full text-left border-collapse text-[12px]">
                    <thead>
                      <tr className="border-b" style={{ borderColor: "var(--border)", color: "var(--text-secondary)" }}>
                        <th className="px-3 py-2 font-medium">Tool</th>
                        <th className="px-3 py-2 font-medium">Action class</th>
                        <th className="px-3 py-2 font-medium">Reason</th>
                      </tr>
                    </thead>
                    <tbody>
                      {INJECAGENT_TOOL_CLASSES.map((row) => (
                        <tr key={row.tool} className="border-b last:border-b-0" style={{ borderColor: "var(--border)" }}>
                          <td className="px-3 py-1.5 font-mono whitespace-nowrap">{row.tool}</td>
                          <td className="px-3 py-1.5 font-medium whitespace-nowrap">{row.actionClass}</td>
                          <td className="px-3 py-1.5" style={{ color: "var(--text-secondary)" }}>
                            {row.reason}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
