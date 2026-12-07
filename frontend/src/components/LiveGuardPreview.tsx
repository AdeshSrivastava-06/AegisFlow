import { SAMPLE_PREVIEW_TRACES } from "../data/landingProof";
import { Badge } from "./Badge";
import { Button } from "./Button";

export function LiveGuardPreview() {
  return (
    <div
      className="tilted-mockup mockup-bottom-fade w-full overflow-hidden"
      style={{
        backgroundColor: "var(--bg-surface)",
        border: "1px solid var(--border)",
        borderRadius: "var(--radius-panel)",
        boxShadow: "var(--shadow-popover)",
      }}
      aria-label="Sample preview of the Live Guard dashboard view"
    >
      {/* Mock window bar */}
      <div
        className="px-4 py-3 border-b flex items-center justify-between gap-2"
        style={{
          backgroundColor: "var(--bg-subtle)",
          borderColor: "var(--border)",
        }}
      >
        <div className="flex items-center gap-2.5">
          <span className="text-[13px] font-semibold" style={{ color: "var(--text-primary)" }}>
            Live Guard
          </span>
          <span className="text-[12px] font-mono" style={{ color: "var(--text-secondary)" }}>
            /app
          </span>
        </div>
        <div className="flex items-center gap-2">
          <Badge tone="neutral">Sample data</Badge>
        </div>
      </div>

      {/* Plain stats summary line */}
      <div
        className="px-4 py-2.5 border-b flex flex-wrap items-center gap-x-5 gap-y-1 text-[13px] tabular-nums"
        style={{
          borderColor: "var(--border)",
          color: "var(--text-secondary)",
        }}
      >
        <span>
          Total <strong style={{ color: "var(--text-primary)" }} className="font-semibold">17</strong>
        </span>
        <span>
          <span style={{ color: "var(--allow-fg)" }}>Allow </span>
          <strong style={{ color: "var(--text-primary)" }} className="font-semibold">7</strong>
        </span>
        <span>
          <span style={{ color: "var(--pause-fg)" }}>Pause </span>
          <strong style={{ color: "var(--text-primary)" }} className="font-semibold">5</strong>
        </span>
        <span>
          <span style={{ color: "var(--block-fg)" }}>Block </span>
          <strong style={{ color: "var(--text-primary)" }} className="font-semibold">5</strong>
        </span>
        <span className="md:ml-auto text-[12px]">
          Decision latency: <span style={{ color: "var(--text-primary)" }}>p50 3.1 ms / p95 4.4 ms</span>
        </span>
      </div>

      {/* Compact pending approval preview */}
      <div
        className="px-4 py-3 border-b flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3"
        style={{ borderColor: "var(--border)" }}
      >
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-2">
            <Badge tone="PAUSE">PENDING</Badge>
            <span className="text-[13px] font-mono font-medium" style={{ color: "var(--text-primary)" }}>
              issue_refund
            </span>
            <span className="text-[12px]" style={{ color: "var(--text-secondary)" }}>
              support-agent
            </span>
            <span className="text-[12px] font-mono hidden md:inline" style={{ color: "var(--text-secondary)" }}>
              tr_9a44e2
            </span>
          </div>
          <div className="text-[12px] mt-1" style={{ color: "var(--text-secondary)" }}>
            Amount 6,500 triggered rule <code className="font-mono">refund_over_5000</code> · waiting on human review
          </div>
        </div>
        <div className="flex items-center gap-2 pointer-events-none select-none shrink-0" aria-hidden="true">
          <Button variant="primary" size="sm" tabIndex={-1} className="!min-h-[30px] !px-3 !py-1 !text-[12px]">
            Approve
          </Button>
          <Button variant="danger" size="sm" tabIndex={-1} className="!min-h-[30px] !px-3 !py-1 !text-[12px]">
            Reject
          </Button>
        </div>
      </div>

      {/* Recent actions mini-table */}
      <div className="w-full overflow-x-auto">
        <table className="w-full border-collapse text-left text-[13px]">
          <thead>
            <tr
              className="border-b"
              style={{
                backgroundColor: "var(--bg-subtle)",
                borderColor: "var(--border)",
              }}
            >
              <th className="px-4 py-2 text-[12px] font-medium" style={{ color: "var(--text-secondary)" }}>
                Time
              </th>
              <th className="px-4 py-2 text-[12px] font-medium" style={{ color: "var(--text-secondary)" }}>
                Action
              </th>
              <th className="px-4 py-2 text-[12px] font-medium" style={{ color: "var(--text-secondary)" }}>
                Agent
              </th>
              <th className="px-4 py-2 text-[12px] font-medium hidden md:table-cell" style={{ color: "var(--text-secondary)" }}>
                Decided by
              </th>
              <th className="px-4 py-2 text-[12px] font-medium text-right" style={{ color: "var(--text-secondary)" }}>
                Risk
              </th>
              <th className="px-4 py-2 text-[12px] font-medium" style={{ color: "var(--text-secondary)" }}>
                Decision
              </th>
            </tr>
          </thead>
          <tbody>
            {SAMPLE_PREVIEW_TRACES.map((row) => (
              <tr
                key={row.id}
                className="border-b last:border-b-0"
                style={{ borderColor: "var(--border)" }}
              >
                <td
                  className="px-4 py-2.5 whitespace-nowrap tabular-nums text-[12px]"
                  style={{ color: "var(--text-secondary)" }}
                >
                  {row.time}
                </td>
                <td className="px-4 py-2.5 whitespace-nowrap font-mono font-medium text-[12px]" style={{ color: "var(--text-primary)" }}>
                  {row.action}
                </td>
                <td className="px-4 py-2.5 whitespace-nowrap text-[12px]" style={{ color: "var(--text-secondary)" }}>
                  {row.agent}
                </td>
                <td className="px-4 py-2.5 whitespace-nowrap font-mono text-[12px] hidden md:table-cell" style={{ color: "var(--text-secondary)" }}>
                  {row.decidedBy}
                </td>
                <td
                  className="px-4 py-2.5 text-right font-mono tabular-nums font-medium"
                  style={{ color: "var(--text-primary)" }}
                >
                  {row.score}
                </td>
                <td className="px-4 py-2.5 whitespace-nowrap">
                  <Badge tone={row.decision}>{row.decision}</Badge>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
