interface JsonDiffProps {
  beforeState: Record<string, unknown> | null;
  afterState: Record<string, unknown> | null;
}

export function JsonDiff({ beforeState, afterState }: JsonDiffProps) {
  const beforeLines = JSON.stringify(beforeState ?? {}, null, 2).split("\n");
  const afterLines = JSON.stringify(afterState ?? {}, null, 2).split("\n");
  const maxLen = Math.max(beforeLines.length, afterLines.length);

  const rows: { kind: "same" | "removed" | "added"; text: string }[] = [];
  for (let i = 0; i < maxLen; i += 1) {
    const b = beforeLines[i];
    const a = afterLines[i];
    if (b === a && b !== undefined) {
      rows.push({ kind: "same", text: `  ${b}` });
    } else {
      if (b !== undefined) rows.push({ kind: "removed", text: `- ${b}` });
      if (a !== undefined) rows.push({ kind: "added", text: `+ ${a}` });
    }
  }

  return (
    <pre
      className="w-full overflow-x-auto whitespace-pre-wrap break-all p-3 text-[12px] font-mono"
      style={{
        backgroundColor: "var(--bg-surface)",
        border: "1px solid var(--border)",
        borderRadius: "var(--radius-control)",
      }}
    >
      {rows.map((r, idx) => (
        <div
          key={idx}
          className="px-1.5"
          style={{
            backgroundColor:
              r.kind === "removed"
                ? "var(--block-bg)"
                : r.kind === "added"
                ? "var(--allow-bg)"
                : "transparent",
            color:
              r.kind === "removed"
                ? "var(--block-fg)"
                : r.kind === "added"
                ? "var(--allow-fg)"
                : "var(--text-primary)",
          }}
        >
          {r.text}
        </div>
      ))}
    </pre>
  );
}
