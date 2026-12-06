import React from "react";

interface TableProps {
  headers: React.ReactNode[];
  alignRight?: number[];
  loading?: boolean;
  emptyText?: string;
  isEmpty?: boolean;
  children: React.ReactNode;
}

export function Table({
  headers,
  alignRight = [],
  loading = false,
  emptyText = "No records found.",
  isEmpty = false,
  children,
}: TableProps) {
  const rightSet = new Set(alignRight);

  return (
    <div
      className="w-full overflow-x-auto"
      style={{
        backgroundColor: "var(--bg-surface)",
        border: "1px solid var(--border)",
        borderRadius: "var(--radius-panel)",
      }}
    >
      <table className="w-full border-collapse text-left text-[13px]">
        <thead>
          <tr
            className="sticky top-0 z-10 border-b"
            style={{
              backgroundColor: "var(--bg-subtle)",
              borderColor: "var(--border)",
            }}
          >
            {headers.map((head, idx) => (
              <th
                key={idx}
                className={`px-3 py-2.5 text-[12px] font-medium whitespace-nowrap ${
                  rightSet.has(idx) ? "text-right" : "text-left"
                }`}
                style={{ color: "var(--text-secondary)" }}
              >
                {head}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {loading ? (
            Array.from({ length: 4 }).map((_, rIdx) => (
              <tr
                key={rIdx}
                className="border-b last:border-b-0"
                style={{ borderColor: "var(--border)", height: "42px" }}
              >
                {headers.map((__, cIdx) => (
                  <td key={cIdx} className="px-3 py-2">
                    <div
                      className="h-3.5 w-20 animate-pulse rounded"
                      style={{ backgroundColor: "var(--bg-subtle)" }}
                    />
                  </td>
                ))}
              </tr>
            ))
          ) : isEmpty ? (
            <tr>
              <td
                colSpan={headers.length}
                className="px-4 py-8 text-center text-[13px]"
                style={{ color: "var(--text-secondary)" }}
              >
                {emptyText}
              </td>
            </tr>
          ) : (
            children
          )}
        </tbody>
      </table>
    </div>
  );
}
