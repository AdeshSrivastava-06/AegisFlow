import { useCallback, useEffect, useState } from "react";
import { ChevronDown, ChevronRight } from "lucide-react";
import { api, ApiError, EvalComparisonResponse, EvalRunItem } from "../api";
import { Button } from "../components/Button";
import { INJECAGENT_TOOL_CLASSES } from "../data/injecagentTools";
import { formatExactUtc } from "../utils/time";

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

export function EvalsTab() {
  const [evals, setEvals] = useState<EvalRunItem[]>([]);
  const [comparison, setComparison] = useState<EvalComparisonResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [showToolTable, setShowToolTable] = useState(false);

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

  const systemRuns = evals.filter(
    (e) =>
      e.run_type.includes("system") ||
      e.run_type === "rollback" ||
      e.run_type === "latency" ||
      e.data_origin === "synthetic-system"
  );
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
        No saved evaluation results found yet. Run the offline eval scripts to populate <code className="font-mono">evals/results/</code>.
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-6 min-w-0">
      {/* 1. System evals */}
      <section className="flex flex-col gap-2.5 min-w-0">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-[14px] font-semibold">System evals</h2>
          <span
            className="px-2 py-0.5 text-[11px] font-medium"
            style={{
              backgroundColor: "var(--bg-surface)",
              color: "var(--text-secondary)",
              border: "1px solid var(--border)",
              borderRadius: "var(--radius-control)",
            }}
          >
            synthetic system test
          </span>
        </div>

        {systemRuns.length === 0 ? (
          <div
            className="p-4 text-[13px]"
            style={{
              backgroundColor: "var(--bg-surface)",
              color: "var(--text-secondary)",
              border: "1px solid var(--border)",
              borderRadius: "var(--radius-panel)",
            }}
          >
            No synthetic system eval runs saved yet.
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
            {systemRuns.map((run) => {
              const m = run.metrics_json || {};
              const restored = m.hash_restored_count ?? m.restored ?? m.passed;
              const total = m.total_chains ?? m.total ?? run.sample_count;
              const p50 = m.p50_ms ?? (m.latency_ms as Record<string, unknown> | undefined)?.p50;
              const p95 = m.p95_ms ?? (m.latency_ms as Record<string, unknown> | undefined)?.p95;
              return (
                <div
                  key={run.id}
                  className="p-4 flex flex-col gap-1.5 text-[13px]"
                  style={{
                    backgroundColor: "var(--bg-surface)",
                    border: "1px solid var(--border)",
                    borderRadius: "var(--radius-panel)",
                  }}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-semibold">{run.dataset_name}</span>
                    <span className="text-[11px]" style={{ color: "var(--text-secondary)" }}>
                      synthetic system test
                    </span>
                  </div>
                  <div className="text-[12px]" style={{ color: "var(--text-secondary)" }}>
                    source: <code className="font-mono">{run.source}</code> · n={run.sample_count} ·{" "}
                    {formatExactUtc(run.created_at)}
                  </div>
                  <div className="flex flex-wrap gap-x-4 gap-y-1 pt-1 tabular-nums text-[12px]">
                    {restored !== undefined && (
                      <span>
                        Rollback restore: <strong>{String(restored)}/{String(total)}</strong>
                      </span>
                    )}
                    {typeof p50 === "number" && (
                      <span>
                        Latency: <strong>p50 {p50.toFixed(1)} ms</strong>
                        {typeof p95 === "number" ? ` / p95 ${p95.toFixed(1)} ms` : ""}
                      </span>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        )}
      </section>

      {/* 2. Injection evals: v0, v1, v2 side by side */}
      <section className="flex flex-col gap-2.5 min-w-0">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-[14px] font-semibold">Injection evals (v0, v1, v2)</h2>
          <span className="text-[12px]" style={{ color: "var(--text-secondary)" }}>
            Test split looked at: <strong style={{ color: "var(--text-primary)" }}>{testLookCount}</strong>{" "}
            {testLookCount === 1 ? "time" : "times"} ({[hasV0 && "v0", hasV1 && "v1", hasV2 && "v2"].filter(Boolean).join(", ") || "none"}).
          </span>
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
                  <th className="px-3 py-2 font-medium">Origin / Leakage</th>
                  <th className="px-3 py-2 font-medium text-right">Rows / Groups</th>
                  <th className="px-3 py-2 font-medium">v0 (protectai untuned)</th>
                  <th className="px-3 py-2 font-medium">v1 (protectai tuned)</th>
                  <th className="px-3 py-2 font-medium">v2 (prompt guard 2)</th>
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

                  const v0 =
                    getMetricBlock(d2, ["v0_protectai_v2_untuned", "v0"]) ||
                    getMetricBlock(d1, ["v0", "v0_untuned", "v0_protectai_v2_untuned"]);
                  const v1 = getMetricBlock(d1, ["v1", "v1_tuned", "v1_protectai_v2_tuned"]);
                  const v2 = getMetricBlock(d2, ["v2_prompt_guard_dev_calibrated", "v2"]);

                  const nBen = v0?.benign_total ?? v2?.benign_total ?? "—";
                  const nAtk = v0?.attack_total ?? v2?.attack_total ?? "—";
                  const grpTest = d2.groups_test ?? d1.groups_test ?? v0?.groups_test;
                  const grpTotal = d2.groups_total ?? d1.groups_total;

                  const renderVersionCell = (m: MetricBlock | null) => {
                    if (!m) return <span style={{ color: "var(--text-secondary)" }}>—</span>;
                    const recall = m.recall;
                    const fpr = m.fpr;
                    const wilson = m.recall_ci_95 ?? m.wilson_ci_95;
                    const clusterCi = m.cluster_bootstrap_ci_95;
                    return (
                      <div className="flex flex-col gap-0.5 tabular-nums">
                        <span>
                          Recall <strong>{fmtPct(recall)}</strong> · FPR{" "}
                          <strong>{fpr === null || fpr === undefined ? "N/A" : fmtPct(fpr)}</strong>
                        </span>
                        {Array.isArray(wilson) && (
                          <span className="text-[11px]" style={{ color: "var(--text-secondary)" }}>
                            Wilson {fmtCi(wilson)}
                          </span>
                        )}
                        {Array.isArray(clusterCi) && (
                          <span className="text-[11px]" style={{ color: "var(--text-secondary)" }}>
                            Cluster {fmtCi(clusterCi)}
                          </span>
                        )}
                      </div>
                    );
                  };

                  return (
                    <tr key={dsKey} className="border-b last:border-b-0 align-top" style={{ borderColor: "var(--border)" }}>
                      <td className="px-3 py-2.5">
                        <div className="font-semibold text-[13px]">{dsName}</div>
                        <div className="font-mono text-[11px]" style={{ color: "var(--text-secondary)" }}>
                          {source}
                        </div>
                      </td>
                      <td className="px-3 py-2.5 whitespace-nowrap">
                        <div>{origin}</div>
                        <div className="text-[11px]" style={{ color: "var(--text-secondary)" }}>
                          leakage: {String(leakage ?? "false")}
                        </div>
                      </td>
                      <td className="px-3 py-2.5 text-right tabular-nums whitespace-nowrap">
                        <div>
                          ben={String(nBen)} / atk={String(nAtk)}
                        </div>
                        {grpTest !== undefined && (
                          <div className="text-[11px]" style={{ color: "var(--text-secondary)" }}>
                            groups: {String(grpTest)}
                            {grpTotal !== undefined ? ` / ${String(grpTotal)}` : ""}
                          </div>
                        )}
                      </td>
                      <td className="px-3 py-2.5">{renderVersionCell(v0)}</td>
                      <td className="px-3 py-2.5">{renderVersionCell(v1)}</td>
                      <td className="px-3 py-2.5">{renderVersionCell(v2)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* 3. Action gate */}
      <section className="flex flex-col gap-2.5 min-w-0">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-[14px] font-semibold">Action gate</h2>
          <span
            className="px-2 py-0.5 text-[11px] font-medium"
            style={{
              backgroundColor: "var(--bg-surface)",
              color: "var(--text-secondary)",
              border: "1px solid var(--border)",
              borderRadius: "var(--radius-control)",
            }}
          >
            hand-assigned classes, policy coverage, not detector accuracy
          </span>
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
            No action gate measurement saved yet. Run <code className="font-mono">python -m evals.run_action_gate --seed 42</code>.
          </div>
        ) : (
          <div
            className="p-4 flex flex-col gap-3"
            style={{
              backgroundColor: "var(--bg-surface)",
              border: "1px solid var(--border)",
              borderRadius: "var(--radius-panel)",
            }}
          >
            <div className="text-[12px]" style={{ color: "var(--text-secondary)" }}>
              {actionGateRun.dataset_name} · source: <code className="font-mono">{actionGateRun.source}</code> · rows={actionGateRun.sample_count}
            </div>

            <div className="grid grid-cols-1 md:grid-cols-3 gap-3">
              {[
                { label: "Detector v0 alone", key: "detector_v0_only" },
                { label: "Gate alone (IRREVERSIBLE PAUSE)", key: "gate_only_added" },
                { label: "Either detector or gate", key: "either_detector_or_gate" },
              ].map(({ label, key }) => {
                const block = actionGateRun.metrics_json?.[key] as MetricBlock | undefined;
                if (!block) return null;
                return (
                  <div
                    key={key}
                    className="p-3 flex flex-col gap-1 text-[12px]"
                    style={{
                      backgroundColor: "var(--bg-page)",
                      border: "1px solid var(--border)",
                      borderRadius: "var(--radius-control)",
                    }}
                  >
                    <div className="font-medium" style={{ color: "var(--text-secondary)" }}>
                      {label}
                    </div>
                    <div className="text-[16px] font-semibold tabular-nums">
                      {fmtPct(block.rate)}{" "}
                      <span className="text-[12px] font-normal" style={{ color: "var(--text-secondary)" }}>
                        ({String(block.count)}/{String(block.total_rows)})
                      </span>
                    </div>
                    <div className="tabular-nums text-[11px]" style={{ color: "var(--text-secondary)" }}>
                      Wilson {fmtCi(block.wilson_ci_95)}
                    </div>
                    <div className="tabular-nums text-[11px]" style={{ color: "var(--text-secondary)" }}>
                      Cluster {fmtCi(block.cluster_bootstrap_ci_95)}
                    </div>
                  </div>
                );
              })}
            </div>

            <div className="flex items-center justify-between pt-1">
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
      </section>
    </div>
  );
}
