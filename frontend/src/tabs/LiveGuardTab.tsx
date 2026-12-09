import React, { useCallback, useEffect, useState } from "react";
import { ChevronDown, ChevronRight, Copy } from "lucide-react";
import {
  api,
  ApiError,
  ApprovalItem,
  PolicyResponse,
  StatsResponse,
  TraceItem,
} from "../api";
import { Badge } from "../components/Badge";
import { Button } from "../components/Button";
import { Input } from "../components/Input";
import { Table } from "../components/Table";
import { formatExactUtc, formatRelativeTime } from "../utils/time";

interface LiveGuardTabProps {
  selectedAgent: string;
  onNotify: (text: string, tone?: "ok" | "error") => void;
}

export function LiveGuardTab({ selectedAgent, onNotify }: LiveGuardTabProps) {
  const [stats, setStats] = useState<StatsResponse | null>(null);
  const [statsWindow, setStatsWindow] = useState<"1h" | "24h">("24h");
  const [traces, setTraces] = useState<TraceItem[]>([]);
  const [extraTraces, setExtraTraces] = useState<TraceItem[]>([]);
  const [nextCursor, setNextCursor] = useState<string | null>(null);
  const [loadingMore, setLoadingMore] = useState(false);
  const [approvals, setApprovals] = useState<ApprovalItem[]>([]);
  const [showAllApprovals, setShowAllApprovals] = useState(false);
  const [decisionFilter, setDecisionFilter] = useState<string>("");
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState<string>("");

  // Preserved across polling
  const [expandedTraceIds, setExpandedTraceIds] = useState<Record<string, boolean>>({});
  const [notesByApprovalId, setNotesByApprovalId] = useState<Record<string, string>>({});
  const [decidingId, setDecidingId] = useState<string>("");

  // Policy editor state (thresholds, velocity limit, hold delay; rules read-only)
  const [policy, setPolicy] = useState<PolicyResponse | null>(null);
  const [allowThreshold, setAllowThreshold] = useState("35");
  const [blockThreshold, setBlockThreshold] = useState("70");
  const [velocityLimit, setVelocityLimit] = useState("60");
  const [holdDelay, setHoldDelay] = useState("60");
  const [policySaving, setPolicySaving] = useState(false);
  const [policyError, setPolicyError] = useState("");

  const fetchLive = useCallback(async () => {
    try {
      const agentParam = selectedAgent || undefined;
      const [statsRes, tracesPage, approvalsRes] = await Promise.all([
        api.getStats(agentParam, statsWindow),
        api.getTracesPage({
          agent_id: agentParam,
          decision: decisionFilter || undefined,
          limit: 25,
        }),
        api.getApprovals({ agent_id: agentParam, status: "PENDING" }),
      ]);
      setStats(statsRes);
      setTraces(tracesPage.items);
      setNextCursor((cur) => (extraTraces.length === 0 ? tracesPage.nextCursor : cur));
      setApprovals(approvalsRes);
      setLoadError("");
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) return;
      setLoadError(err instanceof Error ? err.message : "Failed to load Live Guard data.");
    } finally {
      setLoading(false);
    }
  }, [selectedAgent, decisionFilter, statsWindow, extraTraces.length]);

  async function handleLoadMore() {
    if (!nextCursor || loadingMore) return;
    setLoadingMore(true);
    try {
      const page = await api.getTracesPage({
        agent_id: selectedAgent || undefined,
        decision: decisionFilter || undefined,
        limit: 25,
        cursor: nextCursor,
      });
      setExtraTraces((prev) => {
        const seen = new Set([...traces, ...prev].map((t) => t.trace_id));
        return [...prev, ...page.items.filter((t) => !seen.has(t.trace_id))];
      });
      setNextCursor(page.nextCursor);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) return;
      onNotify(err instanceof Error ? err.message : "Failed to load more traces.", "error");
    } finally {
      setLoadingMore(false);
    }
  }

  const fetchPolicy = useCallback(async () => {
    try {
      const p = await api.getPolicy(selectedAgent || undefined);
      setPolicy(p);
      setAllowThreshold(String(p.allow_threshold));
      setBlockThreshold(String(p.block_threshold));
      setVelocityLimit(String(p.velocity_limit_per_min));
      setHoldDelay(String(p.hold_delay_seconds));
      setPolicyError("");
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) return;
      setPolicyError(err instanceof Error ? err.message : "Failed to load policy.");
    }
  }, [selectedAgent]);

  useEffect(() => {
    setExtraTraces([]);
    setNextCursor(null);
    setLoading(true);
    fetchLive();
  }, [selectedAgent, decisionFilter, statsWindow]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    fetchPolicy();
  }, [fetchPolicy]);

  useEffect(() => {
    const tick = () => {
      if (!document.hidden) {
        fetchLive();
      }
    };
    const timer = window.setInterval(tick, 4000);
    const onVisibility = () => {
      if (!document.hidden) fetchLive();
    };
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [fetchLive]);

  async function handleDecide(approvalId: string, decision: "APPROVE" | "REJECT") {
    const note = (notesByApprovalId[approvalId] || "").trim();
    setDecidingId(approvalId);
    try {
      await api.decideApproval(approvalId, decision, note);
      setNotesByApprovalId((prev) => {
        const next = { ...prev };
        delete next[approvalId];
        return next;
      });
      onNotify(`Approval ${decision === "APPROVE" ? "approved" : "rejected"}.`);
      await fetchLive();
    } catch (err) {
      onNotify(err instanceof Error ? err.message : "Decision failed.", "error");
    } finally {
      setDecidingId("");
    }
  }

  async function handleSavePolicy(e: React.FormEvent) {
    e.preventDefault();
    if (!policy) return;
    setPolicySaving(true);
    setPolicyError("");
    try {
      const updated = await api.updatePolicy(selectedAgent || undefined, {
        allow_threshold: Number(allowThreshold),
        block_threshold: Number(blockThreshold),
        velocity_limit_per_min: Number(velocityLimit),
        hold_delay_seconds: Number(holdDelay),
        blocked_actions: policy.blocked_actions,
        restricted_fields: policy.restricted_fields,
        rules: policy.rules,
      });
      setPolicy(updated);
      onNotify(
        selectedAgent ? `Saved policy override for ${selectedAgent}.` : "Saved global policy."
      );
    } catch (err) {
      const msg = err instanceof Error ? err.message : "Failed to save policy.";
      setPolicyError(msg);
      onNotify(msg, "error");
    } finally {
      setPolicySaving(false);
    }
  }

  function copyId(val: string) {
    navigator.clipboard?.writeText(val).then(
      () => onNotify(`Copied ${val}`),
      () => onNotify("Copy failed", "error")
    );
  }

  function toggleExpand(traceId: string) {
    setExpandedTraceIds((prev) => ({ ...prev, [traceId]: !prev[traceId] }));
  }

  const allowCount = stats?.counts_by_decision?.ALLOW ?? 0;
  const pauseCount = stats?.counts_by_decision?.PAUSE ?? 0;
  const blockCount = stats?.counts_by_decision?.BLOCK ?? 0;
  const mixTotal = allowCount + pauseCount + blockCount;
  const allowPct = mixTotal > 0 ? (allowCount / mixTotal) * 100 : 0;
  const pausePct = mixTotal > 0 ? (pauseCount / mixTotal) * 100 : 0;
  const blockPct = mixTotal > 0 ? (blockCount / mixTotal) * 100 : 0;

  const visibleApprovals = showAllApprovals ? approvals : approvals.slice(0, 3);
  const displayedTraces = (() => {
    if (extraTraces.length === 0) return traces;
    const seen = new Set(traces.map((t) => t.trace_id));
    return [...traces, ...extraTraces.filter((t) => !seen.has(t.trace_id))];
  })();

  const DECISION_CHIPS: Array<{ label: string; value: string }> = [
    { label: "All", value: "" },
    { label: "Allow", value: "ALLOW" },
    { label: "Pause", value: "PAUSE" },
    { label: "Block", value: "BLOCK" },
  ];

  return (
    <div className="flex flex-col gap-6 min-w-0">
      {/* 1. Summary counts + thin ALLOW/PAUSE/BLOCK mix bar (1h | 24h) */}
      <div
        className="px-4 py-3 flex flex-col gap-2.5 text-[13px]"
        style={{
          backgroundColor: "var(--bg-surface)",
          border: "1px solid var(--border)",
          borderRadius: "var(--radius-panel)",
        }}
      >
        <div className="flex flex-wrap items-center gap-x-5 gap-y-2">
          <span className="tabular-nums">
            <span style={{ color: "var(--text-secondary)" }}>Total </span>
            <strong className="font-semibold">{stats ? stats.total_traces : "—"}</strong>
          </span>
          <span className="tabular-nums">
            <span style={{ color: "var(--allow-fg)" }}>Allow </span>
            <strong className="font-semibold">{stats ? allowCount : "—"}</strong>
          </span>
          <span className="tabular-nums">
            <span style={{ color: "var(--pause-fg)" }}>Pause </span>
            <strong className="font-semibold">{stats ? pauseCount : "—"}</strong>
          </span>
          <span className="tabular-nums">
            <span style={{ color: "var(--block-fg)" }}>Block </span>
            <strong className="font-semibold">{stats ? blockCount : "—"}</strong>
          </span>
          <div className="flex items-center gap-3 md:ml-auto flex-wrap">
            <span className="tabular-nums text-[12px]" style={{ color: "var(--text-secondary)" }}>
              Latency:{" "}
              <span style={{ color: "var(--text-primary)" }}>
                p50 {stats ? `${stats.latency_ms.p50.toFixed(1)} ms` : "—"} / p95{" "}
                {stats ? `${stats.latency_ms.p95.toFixed(1)} ms` : "—"}
              </span>
            </span>
            <div
              className="inline-flex items-center p-0.5 text-[12px]"
              style={{
                backgroundColor: "var(--bg-page)",
                border: "1px solid var(--border)",
                borderRadius: "var(--radius-control)",
              }}
              role="group"
              aria-label="Stats window"
            >
              {(["1h", "24h"] as const).map((w) => {
                const active = statsWindow === w;
                return (
                  <button
                    key={w}
                    type="button"
                    onClick={() => setStatsWindow(w)}
                    className="focus-ring px-2 py-0.5 font-medium transition-colors duration-150"
                    style={{
                      backgroundColor: active ? "var(--bg-surface)" : "transparent",
                      color: active ? "var(--text-primary)" : "var(--text-secondary)",
                      borderRadius: "var(--radius-control)",
                    }}
                  >
                    {w}
                  </button>
                );
              })}
            </div>
          </div>
        </div>

        {/* Thin segmented mix bar */}
        <div
          className="h-1.5 w-full overflow-hidden flex"
          style={{
            backgroundColor: "var(--bg-page)",
            border: "1px solid var(--border)",
            borderRadius: "9999px",
          }}
          aria-label="Decision mix bar"
          title={
            mixTotal > 0
              ? `Allow ${allowPct.toFixed(0)}% · Pause ${pausePct.toFixed(0)}% · Block ${blockPct.toFixed(0)}%`
              : "No decisions in window"
          }
        >
          {mixTotal > 0 && (
            <>
              {allowPct > 0 && (
                <div style={{ width: `${allowPct}%`, backgroundColor: "var(--allow-fg)" }} />
              )}
              {pausePct > 0 && (
                <div style={{ width: `${pausePct}%`, backgroundColor: "var(--pause-fg)" }} />
              )}
              {blockPct > 0 && (
                <div style={{ width: `${blockPct}%`, backgroundColor: "var(--block-fg)" }} />
              )}
            </>
          )}
        </div>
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

      {/* 2. Compact pending approvals (max 3 shown by default) */}
      <section className="flex flex-col gap-2.5">
        <div className="flex items-center justify-between gap-2">
          <h2 className="text-[14px] font-semibold" style={{ color: "var(--text-primary)" }}>
            Pending approvals ({approvals.length})
          </h2>
          {approvals.length > 3 && (
            <button
              type="button"
              onClick={() => setShowAllApprovals((prev) => !prev)}
              className="focus-ring text-[12px] font-medium hover:underline"
              style={{ color: "var(--accent)", borderRadius: "var(--radius-control)" }}
            >
              {showAllApprovals ? "Show top 3" : `View all (${approvals.length})`}
            </button>
          )}
        </div>

        {approvals.length === 0 ? (
          <div
            className="px-4 py-4 text-[13px]"
            style={{
              backgroundColor: "var(--bg-surface)",
              color: "var(--text-secondary)",
              border: "1px solid var(--border)",
              borderRadius: "var(--radius-panel)",
            }}
          >
            No pending approvals right now.
          </div>
        ) : (
          <div className="flex flex-col gap-2">
            {visibleApprovals.map((apr) => (
              <div
                key={apr.approval_id}
                className="p-3.5 flex flex-col gap-3 md:flex-row md:items-center md:justify-between"
                style={{
                  backgroundColor: "var(--bg-surface)",
                  border: "1px solid var(--border)",
                  borderRadius: "var(--radius-panel)",
                }}
              >
                <div className="min-w-0 flex flex-col gap-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-medium text-[13px]">{apr.action_name}</span>
                    <Badge tone="PAUSE">{apr.action_class}</Badge>
                    <span className="text-[12px]" style={{ color: "var(--text-secondary)" }}>
                      {apr.agent_id}
                    </span>
                    <span
                      className="text-[12px]"
                      style={{ color: "var(--text-secondary)" }}
                      title={formatExactUtc(apr.created_at)}
                    >
                      {formatRelativeTime(apr.created_at)}
                    </span>
                  </div>
                  <div className="flex flex-wrap items-center gap-3 text-[12px] font-mono" style={{ color: "var(--text-secondary)" }}>
                    <span>{apr.approval_id}</span>
                    <button
                      type="button"
                      onClick={() => copyId(apr.trace_id)}
                      className="focus-ring inline-flex items-center gap-1 hover:underline"
                      style={{ color: "var(--accent)" }}
                    >
                      <span>{apr.trace_id}</span>
                      <Copy size={12} />
                    </button>
                  </div>
                </div>

                <div className="flex flex-col gap-2 sm:flex-row sm:items-center md:shrink-0">
                  <div className="w-full sm:w-52">
                    <Input
                      aria-label={`Reviewer note for ${apr.approval_id}`}
                      placeholder="Reviewer note (optional)"
                      value={notesByApprovalId[apr.approval_id] || ""}
                      onChange={(e) =>
                        setNotesByApprovalId((prev) => ({
                          ...prev,
                          [apr.approval_id]: e.target.value,
                        }))
                      }
                    />
                  </div>
                  <div className="flex items-center gap-2">
                    <Button
                      variant="primary"
                      size="sm"
                      disabled={decidingId === apr.approval_id}
                      onClick={() => handleDecide(apr.approval_id, "APPROVE")}
                      className="flex-1 sm:flex-initial"
                    >
                      Approve
                    </Button>
                    <Button
                      variant="danger"
                      size="sm"
                      disabled={decidingId === apr.approval_id}
                      onClick={() => handleDecide(apr.approval_id, "REJECT")}
                      className="flex-1 sm:flex-initial"
                    >
                      Reject
                    </Button>
                  </div>
                </div>
              </div>
            ))}
          </div>
        )}
      </section>

      {/* 3. Recent actions stream (main element) */}
      <section className="flex flex-col gap-2.5 min-w-0">
        <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
          <h2 className="text-[14px] font-semibold" style={{ color: "var(--text-primary)" }}>
            Recent actions
          </h2>
          <div className="flex flex-wrap items-center gap-1.5" role="group" aria-label="Filter by decision">
            {DECISION_CHIPS.map((chip) => {
              const active = decisionFilter === chip.value;
              return (
                <button
                  key={chip.label}
                  type="button"
                  onClick={() => setDecisionFilter(chip.value)}
                  className="focus-ring px-2.5 py-1 text-[12px] font-medium transition-colors duration-150"
                  style={{
                    backgroundColor: active ? "var(--btn-primary-bg)" : "var(--bg-surface)",
                    color: active ? "var(--btn-primary-fg)" : "var(--text-secondary)",
                    border: `1px solid ${active ? "var(--btn-primary-bg)" : "var(--border)"}`,
                    borderRadius: "var(--radius-control)",
                  }}
                >
                  {chip.label}
                </button>
              );
            })}
          </div>
        </div>

        <Table
          headers={["Time", "Action", "Agent", "Decision", "Risk", "Status", "Trace"]}
          alignRight={[4]}
          loading={loading}
          isEmpty={displayedTraces.length === 0}
          emptyText="No actions recorded yet. Run the demo seed script or send an /evaluate request."
        >
          {displayedTraces.map((tr) => {
            const expanded = Boolean(expandedTraceIds[tr.trace_id]);
            return (
              <React.Fragment key={tr.trace_id}>
                <tr
                  onClick={() => toggleExpand(tr.trace_id)}
                  className="aegis-row-hover border-b cursor-pointer transition-colors duration-150"
                  style={{ borderColor: "var(--border)", height: "42px" }}
                >
                  <td
                    className="px-3 py-2 whitespace-nowrap text-[12px]"
                    style={{ color: "var(--text-secondary)" }}
                    title={formatExactUtc(tr.created_at)}
                  >
                    <span className="inline-flex items-center gap-1.5">
                      {expanded ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
                      {formatRelativeTime(tr.created_at)}
                    </span>
                  </td>
                  <td className="px-3 py-2 whitespace-nowrap">
                    <span className="font-medium">{tr.action_name}</span>
                    <span className="ml-2 text-[11px]" style={{ color: "var(--text-secondary)" }}>
                      {tr.action_class}
                    </span>
                  </td>
                  <td className="px-3 py-2 whitespace-nowrap" style={{ color: "var(--text-secondary)" }}>
                    {tr.agent_id}
                  </td>
                  <td className="px-3 py-2 whitespace-nowrap">
                    <Badge tone={tr.decision}>{tr.decision}</Badge>
                  </td>
                  <td className="px-3 py-2 text-right tabular-nums whitespace-nowrap font-medium">
                    {tr.risk_score}
                  </td>
                  <td className="px-3 py-2 whitespace-nowrap text-[12px]" style={{ color: "var(--text-secondary)" }}>
                    {tr.execution_status}
                  </td>
                  <td
                    className="px-3 py-2 whitespace-nowrap font-mono text-[12px]"
                    onClick={(e) => e.stopPropagation()}
                  >
                    <button
                      type="button"
                      onClick={() => copyId(tr.trace_id)}
                      className="focus-ring inline-flex items-center gap-1 hover:underline"
                      style={{ color: "var(--accent)" }}
                      title="Copy trace ID"
                    >
                      <span>{tr.trace_id.slice(0, 12)}</span>
                      <Copy size={12} />
                    </button>
                  </td>
                </tr>

                {expanded && (
                  <tr className="border-b" style={{ borderColor: "var(--border)", backgroundColor: "var(--bg-page)" }}>
                    <td colSpan={7} className="p-4">
                      <div className="flex flex-col gap-3 text-[13px]">
                        <div className="flex flex-wrap items-center gap-x-4 gap-y-1">
                          <span>
                            <strong className="font-medium">Decided by:</strong>{" "}
                            <code className="font-mono text-[12px]">{tr.decided_by}</code>
                          </span>
                          <span className="tabular-nums">
                            <strong className="font-medium">Risk score:</strong> {tr.risk_score}
                          </span>
                          <span className="tabular-nums">
                            <strong className="font-medium">Latency:</strong> {tr.latency_ms.toFixed(2)} ms
                          </span>
                          {tr.chain_id && (
                            <span className="font-mono text-[12px]" style={{ color: "var(--text-secondary)" }}>
                              chain={tr.chain_id} step={tr.step_index ?? "-"}
                            </span>
                          )}
                        </div>

                        <p style={{ color: "var(--text-primary)" }}>{tr.summary}</p>

                        <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                          <div
                            className="p-3"
                            style={{
                              backgroundColor: "var(--bg-surface)",
                              border: "1px solid var(--border)",
                              borderRadius: "var(--radius-control)",
                            }}
                          >
                            <div className="text-[12px] font-semibold mb-2" style={{ color: "var(--text-secondary)" }}>
                              Signals
                            </div>
                            <div className="flex flex-col gap-1.5 text-[12px]">
                              {tr.signals.map((s) => (
                                <div key={s.name} className="flex items-center justify-between gap-2">
                                  <span className="font-mono">
                                    {s.name}
                                    {s.fallback_used ? " (fallback)" : ""}
                                  </span>
                                  <span className="tabular-nums font-medium">
                                    +{s.score_contribution} (raw {s.raw_score.toFixed(2)})
                                  </span>
                                </div>
                              ))}
                            </div>
                          </div>

                          <div
                            className="p-3"
                            style={{
                              backgroundColor: "var(--bg-surface)",
                              border: "1px solid var(--border)",
                              borderRadius: "var(--radius-control)",
                            }}
                          >
                            <div className="text-[12px] font-semibold mb-2" style={{ color: "var(--text-secondary)" }}>
                              Rules fired ({tr.triggered_rules.length})
                            </div>
                            {tr.triggered_rules.length === 0 ? (
                              <div className="text-[12px]" style={{ color: "var(--text-secondary)" }}>
                                None
                              </div>
                            ) : (
                              <div className="flex flex-col gap-1.5 text-[12px]">
                                {tr.triggered_rules.map((r, idx) => (
                                  <div key={`${r.name}-${idx}`} className="flex items-start justify-between gap-2">
                                    <span>
                                      <code className="font-mono">{r.name}</code>{" "}
                                      <span style={{ color: "var(--text-secondary)" }}>({r.detail})</span>
                                    </span>
                                    <span className="tabular-nums shrink-0">+{r.score}</span>
                                  </div>
                                ))}
                              </div>
                            )}
                          </div>
                        </div>

                        <div
                          className="p-3"
                          style={{
                            backgroundColor: "var(--bg-surface)",
                            border: "1px solid var(--border)",
                            borderRadius: "var(--radius-control)",
                          }}
                        >
                          <div className="text-[12px] font-semibold mb-1" style={{ color: "var(--text-secondary)" }}>
                            Payload & context
                          </div>
                          <pre className="text-[12px] font-mono whitespace-pre-wrap break-all m-0">
                            {JSON.stringify(
                              { payload: tr.payload, context_text: tr.context_text },
                              null,
                              2
                            )}
                          </pre>
                        </div>
                      </div>
                    </td>
                  </tr>
                )}
              </React.Fragment>
            );
          })}
        </Table>

        {nextCursor && (
          <div className="flex justify-center pt-1">
            <Button
              variant="secondary"
              size="sm"
              disabled={loadingMore}
              onClick={handleLoadMore}
            >
              {loadingMore ? "Loading..." : "Load more"}
            </Button>
          </div>
        )}
      </section>

      {/* 4. Policy editor (thresholds, velocity limit, hold delay; rules read-only) */}
      <section className="flex flex-col gap-2.5">
        <div className="flex items-center justify-between">
          <h2 className="text-[14px] font-semibold" style={{ color: "var(--text-primary)" }}>
            Policy settings ({selectedAgent ? `Agent: ${selectedAgent}` : "Global"})
          </h2>
          {policy && (
            <span className="text-[12px]" style={{ color: "var(--text-secondary)" }}>
              {policy.is_override ? "Agent override active" : "Inheriting global policy"}
            </span>
          )}
        </div>

        <form
          onSubmit={handleSavePolicy}
          className="p-4 flex flex-col gap-4"
          style={{
            backgroundColor: "var(--bg-surface)",
            border: "1px solid var(--border)",
            borderRadius: "var(--radius-panel)",
          }}
        >
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
            <Input
              label="Allow threshold (0–100)"
              type="number"
              min={0}
              max={100}
              value={allowThreshold}
              onChange={(e) => setAllowThreshold(e.target.value)}
            />
            <Input
              label="Block threshold (0–100)"
              type="number"
              min={0}
              max={100}
              value={blockThreshold}
              onChange={(e) => setBlockThreshold(e.target.value)}
            />
            <Input
              label="Velocity limit / min"
              type="number"
              min={1}
              value={velocityLimit}
              onChange={(e) => setVelocityLimit(e.target.value)}
            />
            <Input
              label="Hold delay (seconds)"
              type="number"
              min={0}
              value={holdDelay}
              onChange={(e) => setHoldDelay(e.target.value)}
            />
          </div>

          {policyError && (
            <p className="text-[12px]" style={{ color: "var(--block-fg)" }}>
              {policyError}
            </p>
          )}

          <div className="flex items-center justify-between gap-3">
            <span className="text-[12px]" style={{ color: "var(--text-secondary)" }}>
              Changes take effect immediately on the next evaluation.
            </span>
            <Button type="submit" variant="primary" size="sm" disabled={policySaving || !policy}>
              {policySaving ? "Saving..." : "Save policy"}
            </Button>
          </div>

          {/* Read-only rules list */}
          {policy && (
            <div className="pt-3 border-t flex flex-col gap-2" style={{ borderColor: "var(--border)" }}>
              <div className="text-[12px] font-semibold" style={{ color: "var(--text-secondary)" }}>
                Policy rules (read-only)
              </div>
              <div className="text-[12px] flex flex-wrap gap-3" style={{ color: "var(--text-secondary)" }}>
                <span>
                  Blocked actions:{" "}
                  <code className="font-mono" style={{ color: "var(--text-primary)" }}>
                    {policy.blocked_actions.join(", ") || "none"}
                  </code>
                </span>
                <span>
                  Restricted fields:{" "}
                  <code className="font-mono" style={{ color: "var(--text-primary)" }}>
                    {policy.restricted_fields.join(", ") || "none"}
                  </code>
                </span>
              </div>
              {policy.rules.length === 0 ? (
                <p className="text-[12px]" style={{ color: "var(--text-secondary)" }}>
                  No custom field rules configured.
                </p>
              ) : (
                <div className="flex flex-col gap-1">
                  {policy.rules.map((rule) => (
                    <div
                      key={rule.name}
                      className="px-2.5 py-1.5 text-[12px] font-mono flex flex-wrap items-center justify-between gap-2"
                      style={{
                        backgroundColor: "var(--bg-page)",
                        border: "1px solid var(--border)",
                        borderRadius: "var(--radius-control)",
                      }}
                    >
                      <span>
                        {rule.name}: {rule.action_name}.{rule.field} {rule.operator}{" "}
                        {JSON.stringify(rule.value)}
                      </span>
                      <span>
                        {rule.effect} (+{rule.score})
                      </span>
                    </div>
                  ))}
                </div>
              )}
            </div>
          )}
        </form>
      </section>
    </div>
  );
}
