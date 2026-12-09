import { useCallback, useEffect, useState } from "react";
import { AlertTriangle, Copy, RotateCcw, Search } from "lucide-react";
import {
  api,
  ApiError,
  ChainDetailResponse,
  ChainSummaryItem,
  HoldItem,
  RollbackResultItem,
  TraceItem,
} from "../api";
import { Badge } from "../components/Badge";
import { Button } from "../components/Button";
import { Input } from "../components/Input";
import { formatExactUtc, formatRelativeTime } from "../utils/time";

interface RollbackTabProps {
  selectedAgent: string;
  onNotify: (text: string, tone?: "ok" | "error") => void;
}

type ConfirmTarget =
  | { kind: "chain"; id: string; label: string }
  | { kind: "trace"; id: string; label: string }
  | null;

export function RollbackTab({ selectedAgent, onNotify }: RollbackTabProps) {
  const [chains, setChains] = useState<ChainSummaryItem[]>([]);
  const [holds, setHolds] = useState<HoldItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");

  // Lookup & selected chain/trace
  const [lookupInput, setLookupInput] = useState("");
  const [lookupLoading, setLookupLoading] = useState(false);
  const [lookupError, setLookupError] = useState("");
  const [activeChain, setActiveChain] = useState<ChainDetailResponse | null>(null);
  const [selectedTrace, setSelectedTrace] = useState<TraceItem | null>(null);
  const [traceLoading, setTraceLoading] = useState(false);

  // Rollback modal & results
  const [confirmTarget, setConfirmTarget] = useState<ConfirmTarget>(null);
  const [rollingBack, setRollingBack] = useState(false);
  const [rollbackResults, setRollbackResults] = useState<RollbackResultItem[]>([]);
  const [confirmingTraceId, setConfirmingTraceId] = useState("");

  // Hold actions & live countdown tick
  const [actingHoldId, setActingHoldId] = useState("");
  const [holdElapsedSec, setHoldElapsedSec] = useState(0);

  const fetchOverview = useCallback(async () => {
    try {
      const agentParam = selectedAgent || undefined;
      const [chainsRes, holdsRes] = await Promise.all([
        api.getChains({ agent_id: agentParam, limit: 30 }),
        api.getHolds({ agent_id: agentParam }),
      ]);
      setChains(chainsRes);
      setHolds(holdsRes);
      setHoldElapsedSec(0);
      setLoadError("");
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) return;
      setLoadError(err instanceof Error ? err.message : "Failed to load rollback and hold data.");
    } finally {
      setLoading(false);
    }
  }, [selectedAgent]);

  useEffect(() => {
    setLoading(true);
    fetchOverview();
  }, [fetchOverview]);

  // Refresh holds/chains every 5s when visible
  useEffect(() => {
    const timer = window.setInterval(() => {
      if (!document.hidden) fetchOverview();
    }, 5000);
    return () => window.clearInterval(timer);
  }, [fetchOverview]);

  // 1-second live countdown tick for seconds_remaining
  useEffect(() => {
    const ticker = window.setInterval(() => {
      setHoldElapsedSec((prev) => prev + 1);
    }, 1000);
    return () => window.clearInterval(ticker);
  }, []);

  // Close confirm modal on Escape
  useEffect(() => {
    if (!confirmTarget) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !rollingBack) setConfirmTarget(null);
    };
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [confirmTarget, rollingBack]);

  async function loadChain(chainId: string) {
    setLookupLoading(true);
    setLookupError("");
    setRollbackResults([]);
    try {
      const detail = await api.getChain(chainId);
      setActiveChain(detail);
      if (detail.steps.length > 0) {
        await loadTraceDetail(detail.steps[0].trace_id);
      } else {
        setSelectedTrace(null);
      }
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) return;
      setLookupError(err instanceof Error ? err.message : "Failed to load chain.");
    } finally {
      setLookupLoading(false);
    }
  }

  async function loadTraceDetail(traceId: string) {
    setTraceLoading(true);
    try {
      const tr = await api.getTrace(traceId);
      setSelectedTrace(tr);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) return;
      onNotify(err instanceof Error ? err.message : "Failed to load trace.", "error");
    } finally {
      setTraceLoading(false);
    }
  }

  async function handleLookup(e: React.FormEvent) {
    e.preventDefault();
    const q = lookupInput.trim();
    if (!q) return;
    setLookupLoading(true);
    setLookupError("");
    setRollbackResults([]);
    try {
      const chain = await api.getChain(q);
      setActiveChain(chain);
      if (chain.steps.length > 0) {
        await loadTraceDetail(chain.steps[0].trace_id);
      } else {
        setSelectedTrace(null);
      }
    } catch (chainErr) {
      if (chainErr instanceof ApiError && chainErr.status === 401) {
        setLookupLoading(false);
        return;
      }
      try {
        const tr = await api.getTrace(q);
        setActiveChain(null);
        setSelectedTrace(tr);
      } catch (traceErr) {
        if (traceErr instanceof ApiError && traceErr.status === 401) return;
        setLookupError(`No chain or trace found for "${q}".`);
      }
    } finally {
      setLookupLoading(false);
    }
  }

  async function executeConfirmedRollback() {
    if (!confirmTarget) return;
    setRollingBack(true);
    try {
      if (confirmTarget.kind === "chain") {
        const res = await api.rollbackChain(confirmTarget.id);
        setRollbackResults(res.results);
        onNotify(`Chain ${res.chain_id} rollback processed (${res.results.length} steps).`);
        await loadChain(res.chain_id);
      } else {
        const res = await api.rollbackAction(confirmTarget.id);
        setRollbackResults([res]);
        onNotify(`Trace ${res.trace_id} rollback: ${res.outcome}.`);
        await loadTraceDetail(res.trace_id);
        if (activeChain) {
          const refreshed = await api.getChain(activeChain.chain_id);
          setActiveChain(refreshed);
        }
      }
      await fetchOverview();
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) return;
      onNotify(err instanceof Error ? err.message : "Rollback failed.", "error");
    } finally {
      setRollingBack(false);
      setConfirmTarget(null);
    }
  }

  async function handleConfirmRestore(traceId: string) {
    setConfirmingTraceId(traceId);
    try {
      const res = await api.confirmRollback(traceId);
      setRollbackResults((prev) =>
        prev.map((r) =>
          r.trace_id === traceId
            ? { ...r, rollback_status: res.rollback_status, rollback_confirmed_at: res.rollback_confirmed_at }
            : r
        )
      );
      if (selectedTrace?.trace_id === traceId) {
        setSelectedTrace((cur) =>
          cur
            ? { ...cur, rollback_status: res.rollback_status, rollback_confirmed_at: res.rollback_confirmed_at }
            : cur
        );
      }
      if (activeChain) {
        const refreshed = await api.getChain(activeChain.chain_id);
        setActiveChain(refreshed);
      }
      await fetchOverview();
      onNotify("Marked restore applied.");
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) return;
      onNotify(err instanceof Error ? err.message : "Confirm failed.", "error");
    } finally {
      setConfirmingTraceId("");
    }
  }

  async function handleHoldAction(holdId: string, action: "cancel" | "release") {
    setActingHoldId(holdId);
    try {
      if (action === "cancel") {
        await api.cancelHold(holdId);
        onNotify("Hold cancelled.");
      } else {
        await api.releaseHold(holdId);
        onNotify("Hold released.");
      }
      await fetchOverview();
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) return;
      onNotify(err instanceof Error ? err.message : `Hold ${action} failed.`, "error");
    } finally {
      setActingHoldId("");
    }
  }

  function copyText(val: string) {
    navigator.clipboard?.writeText(val).then(
      () => onNotify(`Copied ${val}`),
      () => onNotify("Copy failed", "error")
    );
  }

  return (
    <div className="flex flex-col gap-6 min-w-0">
      {/* Plain notice about ROLLED_BACK semantics */}
      <div
        className="px-4 py-3 text-[13px] flex items-start gap-2.5"
        style={{
          backgroundColor: "var(--bg-surface)",
          border: "1px solid var(--border)",
          borderRadius: "var(--radius-panel)",
          color: "var(--text-secondary)",
        }}
      >
        <AlertTriangle size={16} className="shrink-0 mt-0.5" style={{ color: "var(--pause-fg)" }} />
        <span>
          <strong style={{ color: "var(--text-primary)" }}>ROLLED_BACK</strong> means restore data or
          compensating instructions were issued, not automatically applied to external systems. After your
          agent or operator applies the restore, click <strong style={{ color: "var(--text-primary)" }}>Mark restore applied</strong>.
        </span>
      </div>

      {loadError && (
        <div
          className="px-4 py-3 text-[13px]"
          style={{
            backgroundColor: "var(--block-bg)",
            color: "var(--block-fg)",
            border: "1px solid var(--block-border)",
            borderRadius: "var(--radius-panel)",
          }}
        >
          {loadError}
        </div>
      )}

      {/* 1. Trace or chain lookup + recent chains */}
      <section className="flex flex-col gap-3 min-w-0">
        <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
          <h2 className="text-[14px] font-semibold" style={{ color: "var(--text-primary)" }}>
            Chains &amp; trace lookup
          </h2>
          <form onSubmit={handleLookup} className="flex items-center gap-2 w-full sm:w-auto">
            <div className="w-full sm:w-64">
              <Input
                aria-label="Chain ID or Trace ID"
                placeholder="Paste chain_id or trace_id"
                value={lookupInput}
                onChange={(e) => setLookupInput(e.target.value)}
              />
            </div>
            <Button type="submit" variant="secondary" size="sm" disabled={lookupLoading || !lookupInput.trim()}>
              <Search size={14} />
              <span>{lookupLoading ? "Loading..." : "Lookup"}</span>
            </Button>
          </form>
        </div>

        {lookupError && (
          <div
            className="px-3 py-2 text-[12px]"
            style={{
              backgroundColor: "var(--block-bg)",
              color: "var(--block-fg)",
              border: "1px solid var(--block-border)",
              borderRadius: "var(--radius-control)",
            }}
          >
            {lookupError}
          </div>
        )}

        {loading ? (
          <div
            className="p-4 text-[13px]"
            style={{
              backgroundColor: "var(--bg-surface)",
              color: "var(--text-secondary)",
              border: "1px solid var(--border)",
              borderRadius: "var(--radius-panel)",
            }}
          >
            Loading recent chains...
          </div>
        ) : chains.length === 0 ? (
          <div
            className="p-4 text-[13px]"
            style={{
              backgroundColor: "var(--bg-surface)",
              color: "var(--text-secondary)",
              border: "1px solid var(--border)",
              borderRadius: "var(--radius-panel)",
            }}
          >
            No multi-step chains recorded yet. Run the demo or Keys &amp; Test chain scenario to inspect rollback steps.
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
            <table className="w-full text-left border-collapse text-[13px]">
              <thead>
                <tr className="border-b" style={{ borderColor: "var(--border)", color: "var(--text-secondary)" }}>
                  <th className="px-3 py-2 font-medium">Chain</th>
                  <th className="px-3 py-2 font-medium">Agent</th>
                  <th className="px-3 py-2 font-medium text-right">Steps</th>
                  <th className="px-3 py-2 font-medium">Rollback state</th>
                  <th className="px-3 py-2 font-medium">Last activity</th>
                  <th className="px-3 py-2 font-medium text-right">Action</th>
                </tr>
              </thead>
              <tbody>
                {chains.map((ch) => {
                  const isSelected = activeChain?.chain_id === ch.chain_id;
                  return (
                    <tr
                      key={ch.chain_id}
                      onClick={() => loadChain(ch.chain_id)}
                      className="aegis-row-hover border-b last:border-b-0 cursor-pointer"
                      style={{
                        borderColor: "var(--border)",
                        backgroundColor: isSelected ? "var(--bg-page)" : undefined,
                      }}
                    >
                      <td className="px-3 py-2 font-mono text-[12px] whitespace-nowrap">{ch.chain_id}</td>
                      <td className="px-3 py-2 whitespace-nowrap" style={{ color: "var(--text-secondary)" }}>
                        {ch.agent_id}
                      </td>
                      <td className="px-3 py-2 text-right tabular-nums">{ch.step_count}</td>
                      <td className="px-3 py-2 whitespace-nowrap">
                        <span className="text-[12px] font-medium">{ch.rollback_state}</span>
                        {ch.has_failed_step && (
                          <span className="ml-2 text-[11px]" style={{ color: "var(--block-fg)" }}>
                            has failed step
                          </span>
                        )}
                      </td>
                      <td
                        className="px-3 py-2 whitespace-nowrap text-[12px]"
                        style={{ color: "var(--text-secondary)" }}
                        title={formatExactUtc(ch.last_at)}
                      >
                        {formatRelativeTime(ch.last_at)}
                      </td>
                      <td className="px-3 py-2 text-right whitespace-nowrap" onClick={(e) => e.stopPropagation()}>
                        <Button
                          variant="secondary"
                          size="sm"
                          onClick={() =>
                            setConfirmTarget({
                              kind: "chain",
                              id: ch.chain_id,
                              label: `Roll back chain ${ch.chain_id} (${ch.step_count} steps) in reverse order?`,
                            })
                          }
                        >
                          <RotateCcw size={13} />
                          <span>Rollback chain</span>
                        </Button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}
      </section>

      {/* 2. Active chain steps */}
      {activeChain && (
        <section
          className="p-4 flex flex-col gap-3 min-w-0"
          style={{
            backgroundColor: "var(--bg-surface)",
            border: "1px solid var(--border)",
            borderRadius: "var(--radius-panel)",
          }}
        >
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h3 className="text-[14px] font-semibold">
                Chain <code className="font-mono">{activeChain.chain_id}</code> ({activeChain.steps.length} steps)
              </h3>
              <p className="text-[12px]" style={{ color: "var(--text-secondary)" }}>
                Click any step to inspect its before/after JSON diff or trigger a single-step rollback.
              </p>
            </div>
            <Button
              variant="primary"
              size="sm"
              onClick={() =>
                setConfirmTarget({
                  kind: "chain",
                  id: activeChain.chain_id,
                  label: `Roll back chain ${activeChain.chain_id} (${activeChain.steps.length} steps) in reverse order?`,
                })
              }
            >
              <RotateCcw size={13} />
              <span>Rollback chain</span>
            </Button>
          </div>

          <div className="flex flex-col gap-2">
            {activeChain.steps.map((step) => {
              const isStepSelected = selectedTrace?.trace_id === step.trace_id;
              const uncertainClass = step.action_class !== "REVERSIBLE";
              const needsConfirm =
                step.rollback_status === "ROLLED_BACK" && !step.rollback_confirmed_at;
              return (
                <div
                  key={step.trace_id}
                  onClick={() => loadTraceDetail(step.trace_id)}
                  className="p-3 flex flex-col gap-2 cursor-pointer transition-colors duration-150"
                  style={{
                    backgroundColor: isStepSelected ? "var(--bg-page)" : "var(--bg-surface)",
                    border: `1px solid ${isStepSelected ? "var(--accent)" : "var(--border)"}`,
                    borderRadius: "var(--radius-control)",
                  }}
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-mono text-[12px]" style={{ color: "var(--text-secondary)" }}>
                        #{step.step_index ?? "-"}
                      </span>
                      <span className="font-medium text-[13px]">{step.action_name}</span>
                      <span className="text-[11px]" style={{ color: "var(--text-secondary)" }}>
                        {step.action_class}
                      </span>
                      <Badge tone={step.decision}>{step.decision}</Badge>
                      <span className="text-[12px]" style={{ color: "var(--text-secondary)" }}>
                        exec: {step.execution_status}
                      </span>
                      <span className="text-[12px] font-medium">
                        rollback: {step.rollback_status}
                      </span>
                      {uncertainClass && (
                        <span
                          className="inline-flex items-center gap-1 text-[11px] font-medium"
                          style={{ color: "var(--pause-fg)" }}
                        >
                          <AlertTriangle size={12} />
                          Effect uncertain ({step.action_class.toLowerCase()})
                        </span>
                      )}
                    </div>

                    <div className="flex items-center gap-2" onClick={(e) => e.stopPropagation()}>
                      {needsConfirm && (
                        <Button
                          variant="secondary"
                          size="sm"
                          disabled={confirmingTraceId === step.trace_id}
                          onClick={() => handleConfirmRestore(step.trace_id)}
                        >
                          {confirmingTraceId === step.trace_id ? "Saving..." : "Mark restore applied"}
                        </Button>
                      )}
                      {step.rollback_confirmed_at && (
                        <span className="text-[11px]" style={{ color: "var(--allow-fg)" }}>
                          Restore confirmed
                        </span>
                      )}
                      <Button
                        variant="secondary"
                        size="sm"
                        onClick={() =>
                          setConfirmTarget({
                            kind: "trace",
                            id: step.trace_id,
                            label: `Issue rollback for single step ${step.action_name} (${step.trace_id})?`,
                          })
                        }
                      >
                        Rollback step
                      </Button>
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        </section>
      )}

      {/* 3. Per-step rollback result list (including skipped steps) */}
      {rollbackResults.length > 0 && (
        <section
          className="p-4 flex flex-col gap-2.5 min-w-0"
          style={{
            backgroundColor: "var(--bg-surface)",
            border: "1px solid var(--border)",
            borderRadius: "var(--radius-panel)",
          }}
        >
          <h3 className="text-[14px] font-semibold">Rollback results ({rollbackResults.length})</h3>
          <div className="flex flex-col gap-2">
            {rollbackResults.map((res) => (
              <div
                key={res.trace_id}
                className="p-3 flex flex-col gap-1.5 text-[12px]"
                style={{
                  backgroundColor: "var(--bg-page)",
                  border: "1px solid var(--border)",
                  borderRadius: "var(--radius-control)",
                }}
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono" style={{ color: "var(--text-secondary)" }}>
                      #{res.step_index ?? "-"}
                    </span>
                    <span className="font-semibold text-[13px]">{res.action_name}</span>
                    <span className="font-mono">{res.outcome}</span>
                    <span style={{ color: "var(--text-secondary)" }}>status={res.rollback_status}</span>
                    {res.effect_uncertain && (
                      <span className="inline-flex items-center gap-1 font-medium" style={{ color: "var(--pause-fg)" }}>
                        <AlertTriangle size={12} />
                        Effect uncertain
                      </span>
                    )}
                  </div>
                  {res.rollback_status === "ROLLED_BACK" && !res.rollback_confirmed_at && (
                    <Button
                      variant="secondary"
                      size="sm"
                      disabled={confirmingTraceId === res.trace_id}
                      onClick={() => handleConfirmRestore(res.trace_id)}
                    >
                      {confirmingTraceId === res.trace_id ? "Saving..." : "Mark restore applied"}
                    </Button>
                  )}
                </div>
                <p style={{ color: "var(--text-secondary)" }}>{res.message}</p>
                {res.compensating_action && (
                  <div className="font-mono" style={{ color: "var(--text-primary)" }}>
                    compensating_action={res.compensating_action} payload={JSON.stringify(res.compensating_payload)}
                  </div>
                )}
              </div>
            ))}
          </div>
        </section>
      )}

      {/* 4. Selected trace JSON before & after diff */}
      {(traceLoading || selectedTrace) && (
        <section
          className="p-4 flex flex-col gap-3 min-w-0"
          style={{
            backgroundColor: "var(--bg-surface)",
            border: "1px solid var(--border)",
            borderRadius: "var(--radius-panel)",
          }}
        >
          {traceLoading || !selectedTrace ? (
            <div className="text-[13px]" style={{ color: "var(--text-secondary)" }}>
              Loading trace state diff...
            </div>
          ) : (
            <>
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <h3 className="text-[14px] font-semibold">State diff</h3>
                  <button
                    type="button"
                    onClick={() => copyText(selectedTrace.trace_id)}
                    className="focus-ring inline-flex items-center gap-1 font-mono text-[12px] hover:underline"
                    style={{ color: "var(--accent)" }}
                  >
                    <span>{selectedTrace.trace_id}</span>
                    <Copy size={12} />
                  </button>
                  <Badge tone={selectedTrace.decision}>{selectedTrace.decision}</Badge>
                  <span className="text-[12px]" style={{ color: "var(--text-secondary)" }}>
                    {selectedTrace.action_name} · {selectedTrace.rollback_status}
                  </span>
                </div>
                <div className="flex items-center gap-2">
                  {selectedTrace.rollback_status === "ROLLED_BACK" && !selectedTrace.rollback_confirmed_at && (
                    <Button
                      variant="secondary"
                      size="sm"
                      disabled={confirmingTraceId === selectedTrace.trace_id}
                      onClick={() => handleConfirmRestore(selectedTrace.trace_id)}
                    >
                      {confirmingTraceId === selectedTrace.trace_id ? "Saving..." : "Mark restore applied"}
                    </Button>
                  )}
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={() =>
                      setConfirmTarget({
                        kind: "trace",
                        id: selectedTrace.trace_id,
                        label: `Issue rollback for trace ${selectedTrace.trace_id} (${selectedTrace.action_name})?`,
                      })
                    }
                  >
                    <RotateCcw size={13} />
                    <span>Rollback trace</span>
                  </Button>
                </div>
              </div>

              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                <div
                  className="p-3 min-w-0"
                  style={{
                    backgroundColor: "var(--diff-before-bg)",
                    border: "1px solid var(--diff-before-border)",
                    borderRadius: "var(--radius-control)",
                  }}
                >
                  <div className="text-[12px] font-semibold mb-1.5" style={{ color: "var(--block-fg)" }}>
                    before_state
                  </div>
                  <pre className="text-[12px] font-mono whitespace-pre-wrap break-all m-0" style={{ color: "var(--text-primary)" }}>
                    {selectedTrace.before_state ? JSON.stringify(selectedTrace.before_state, null, 2) : "null"}
                  </pre>
                </div>
                <div
                  className="p-3 min-w-0"
                  style={{
                    backgroundColor: "var(--diff-after-bg)",
                    border: "1px solid var(--diff-after-border)",
                    borderRadius: "var(--radius-control)",
                  }}
                >
                  <div className="text-[12px] font-semibold mb-1.5" style={{ color: "var(--allow-fg)" }}>
                    after_state
                  </div>
                  <pre className="text-[12px] font-mono whitespace-pre-wrap break-all m-0" style={{ color: "var(--text-primary)" }}>
                    {selectedTrace.after_state ? JSON.stringify(selectedTrace.after_state, null, 2) : "null"}
                  </pre>
                </div>
              </div>
            </>
          )}
        </section>
      )}

      {/* 5. Hold queue with live countdown */}
      <section className="flex flex-col gap-2.5 min-w-0">
        <h2 className="text-[14px] font-semibold" style={{ color: "var(--text-primary)" }}>
          Hold queue ({holds.length})
        </h2>

        {holds.length === 0 ? (
          <div
            className="p-4 text-[13px]"
            style={{
              backgroundColor: "var(--bg-surface)",
              color: "var(--text-secondary)",
              border: "1px solid var(--border)",
              borderRadius: "var(--radius-panel)",
            }}
          >
            No holds in queue. Approved irreversible actions appear here during their hold window.
          </div>
        ) : (
          <div className="flex flex-col gap-2">
            {holds.map((hold) => {
              const liveRemaining =
                hold.status === "HELD" ? Math.max(0, hold.seconds_remaining - holdElapsedSec) : 0;
              const effectiveStatus =
                hold.status === "HELD" && liveRemaining === 0 ? "READY_TO_EXECUTE" : hold.status;
              const canAct = effectiveStatus === "HELD" || effectiveStatus === "READY_TO_EXECUTE";
              return (
                <div
                  key={hold.hold_id}
                  className="p-3.5 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between"
                  style={{
                    backgroundColor: "var(--bg-surface)",
                    border: "1px solid var(--border)",
                    borderRadius: "var(--radius-panel)",
                  }}
                >
                  <div className="min-w-0 flex flex-col gap-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-medium text-[13px]">{hold.action_name}</span>
                      <span className="text-[12px]" style={{ color: "var(--text-secondary)" }}>
                        {hold.agent_id}
                      </span>
                      <span className="font-mono text-[12px] font-medium">{effectiveStatus}</span>
                      {effectiveStatus === "HELD" && (
                        <span className="tabular-nums text-[12px]" style={{ color: "var(--pause-fg)" }}>
                          {liveRemaining}s remaining
                        </span>
                      )}
                    </div>
                    <div className="font-mono text-[12px]" style={{ color: "var(--text-secondary)" }}>
                      {hold.hold_id} · trace {hold.trace_id}
                    </div>
                  </div>

                  {canAct && (
                    <div className="flex items-center gap-2 shrink-0">
                      <Button
                        variant="secondary"
                        size="sm"
                        disabled={actingHoldId === hold.hold_id}
                        onClick={() => handleHoldAction(hold.hold_id, "release")}
                      >
                        Release
                      </Button>
                      <Button
                        variant="danger"
                        size="sm"
                        disabled={actingHoldId === hold.hold_id}
                        onClick={() => handleHoldAction(hold.hold_id, "cancel")}
                      >
                        Cancel
                      </Button>
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </section>

      {/* Confirm rollback modal */}
      {confirmTarget && (
        <div
          className="fixed inset-0 z-50 flex items-center justify-center p-4"
          style={{ backgroundColor: "rgba(17, 24, 39, 0.35)" }}
          role="dialog"
          aria-modal="true"
          aria-labelledby="rollback-confirm-title"
          onClick={() => !rollingBack && setConfirmTarget(null)}
        >
          <div
            className="w-full max-w-md p-5 flex flex-col gap-4"
            style={{
              backgroundColor: "var(--bg-surface)",
              border: "1px solid var(--border)",
              borderRadius: "var(--radius-panel)",
            }}
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex flex-col gap-1.5">
              <h3 id="rollback-confirm-title" className="text-[15px] font-semibold">
                Confirm rollback
              </h3>
              <p className="text-[13px]" style={{ color: "var(--text-secondary)" }}>
                {confirmTarget.label}
              </p>
              <p className="text-[12px]" style={{ color: "var(--text-secondary)" }}>
                This issues restore snapshots / compensating instructions and marks eligible steps ROLLED_BACK.
              </p>
            </div>
            <div className="flex items-center justify-end gap-2">
              <Button
                variant="secondary"
                size="sm"
                disabled={rollingBack}
                onClick={() => setConfirmTarget(null)}
              >
                Cancel
              </Button>
              <Button
                variant="primary"
                size="sm"
                disabled={rollingBack}
                onClick={executeConfirmedRollback}
              >
                {rollingBack ? "Rolling back..." : "Confirm rollback"}
              </Button>
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
