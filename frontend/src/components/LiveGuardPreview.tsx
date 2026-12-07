import { SAMPLE_PREVIEW_TRACES } from "../data/landingProof";
import { Badge } from "./Badge";
import { Button } from "./Button";

export function LiveGuardPreview() {
  return (
    <div
      className="tilted-mockup w-full overflow-hidden"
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
        className="px-3.5 py-2.5 border-b flex items-center justify-between gap-2"
        style={{
          backgroundColor: "var(--bg-subtle)",
          borderColor: "var(--border)",
        }}
      >
        <div className="flex items-center gap-2">
          <span className="text-[12px] font-semibold" style={{ color: "var(--text-primary)" }}>
            Live Guard
          </span>
          <span className="text-[12px] font-mono" style={{ color: "var(--text-secondary)" }}>
            /app
          </span>
        </div>
        <Badge tone="neutral">Sample data</Badge>
      </div>

      {/* Plain stats summary line */}
      <div
        className="px-3.5 py-2 border-b text-[12px] tabular-nums"
        style={{
          borderColor: "var(--border)",
          color: "var(--text-secondary)",
        }}
      >
        <span style={{ color: "var(--text-primary)" }} className="font-medium">
          17 traces
        </span>{" "}
        ·{" "}
        <span style={{ color: "var(--allow-fg)" }} className="font-medium">
          7 ALLOW
        </span>{" "}
        ·{" "}
        <span style={{ color: "var(--pause-fg)" }} className="font-medium">
          5 PAUSE
        </span>{" "}
        ·{" "}
        <span style={{ color: "var(--block-fg)" }} className="font-medium">
          5 BLOCK
        </span>
      </div>

      {/* Compact pending approval preview */}
      <div
        className="px-3.5 py-2.5 border-b flex flex-wrap items-center justify-between gap-2"
        style={{ borderColor: "var(--border)" }}
      >
        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <Badge tone="PAUSE">PENDING</Badge>
            <span className="text-[12px] font-mono font-medium" style={{ color: "var(--text-primary)" }}>
              issue_refund
            </span>
            <span className="text-[12px]" style={{ color: "var(--text-secondary)" }}>
              support-agent
            </span>
          </div>
          <div className="text-[11px] mt-0.5" style={{ color: "var(--text-secondary)" }}>
            Amount 6,500 triggered refund_over_5000
          </div>
        </div>
        <div className="flex items-center gap-1.5 pointer-events-none select-none" aria-hidden="true">
          <Button variant="primary" size="sm" tabIndex={-1} className="!min-h-[28px] !px-2.5 !py-1 !text-[12px]">
            Approve
          </Button>
          <Button variant="danger" size="sm" tabIndex={-1} className="!min-h-[28px] !px-2.5 !py-1 !text-[12px]">
            Reject
          </Button>
        </div>
      </div>

      {/* Recent actions mini-table */}
      <div className="w-full overflow-x-auto">
        <table className="w-full border-collapse text-left text-[12px]">
          <thead>
            <tr
              className="border-b"
              style={{
                backgroundColor: "var(--bg-subtle)",
                borderColor: "var(--border)",
              }}
            >
              <th className="px-3 py-2 font-medium" style={{ color: "var(--text-secondary)" }}>
                Time
              </th>
              <th className="px-3 py-2 font-medium" style={{ color: "var(--text-secondary)" }}>
                Agent / Action
              </th>
              <th className="px-3 py-2 font-medium text-right" style={{ color: "var(--text-secondary)" }}>
                Score
              </th>
              <th className="px-3 py-2 font-medium" style={{ color: "var(--text-secondary)" }}>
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
                  className="px-3 py-2 whitespace-nowrap tabular-nums"
                  style={{ color: "var(--text-secondary)" }}
                >
                  {row.time}
                </td>
                <td className="px-3 py-2 whitespace-nowrap">
                  <span className="font-mono font-medium" style={{ color: "var(--text-primary)" }}>
                    {row.action}
                  </span>
                  <span className="ml-1.5" style={{ color: "var(--text-secondary)" }}>
                    {row.agent}
                  </span>
                </td>
                <td
                  className="px-3 py-2 text-right font-mono tabular-nums"
                  style={{ color: "var(--text-primary)" }}
                >
                  {row.score}
                </td>
                <td className="px-3 py-2 whitespace-nowrap">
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
