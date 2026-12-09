export function GatewayFlowDiagram() {
  return (
    <div
      className="w-full p-5 sm:p-6"
      style={{
        backgroundColor: "var(--bg-surface)",
        border: "1px solid var(--border)",
        borderRadius: "var(--radius-panel)",
      }}
    >
      <div className="flex items-center justify-between mb-4">
        <span className="text-[12px] font-medium" style={{ color: "var(--text-secondary)" }}>
          Request path
        </span>
        <span className="text-[12px] font-mono" style={{ color: "var(--text-secondary)" }}>
          POST /v1/actions/evaluate
        </span>
      </div>

      {/* Desktop / tablet horizontal diagram */}
      <svg
        viewBox="0 0 580 248"
        className="hidden sm:block w-full h-auto"
        role="img"
        aria-label="Diagram showing AI agents routing tool requests through one AegisFlow gateway with ALLOW, PAUSE, and BLOCK decisions."
      >
        {/* Agent -> Gateway paths */}
        <path d="M 140 46 C 182 46, 182 124, 222 124" fill="none" stroke="var(--border)" strokeWidth="1.5" />
        <path d="M 140 46 C 182 46, 182 124, 222 124" fill="none" stroke="var(--accent)" strokeWidth="1.5" className="flow-dash" />

        <path d="M 140 124 L 222 124" fill="none" stroke="var(--border)" strokeWidth="1.5" />
        <path d="M 140 124 L 222 124" fill="none" stroke="var(--accent)" strokeWidth="1.5" className="flow-dash" />

        <path d="M 140 202 C 182 202, 182 124, 222 124" fill="none" stroke="var(--border)" strokeWidth="1.5" />
        <path d="M 140 202 C 182 202, 182 124, 222 124" fill="none" stroke="var(--accent)" strokeWidth="1.5" className="flow-dash" />

        {/* Gateway -> Tool paths */}
        <path d="M 358 98 C 392 98, 400 46, 440 46" fill="none" stroke="var(--allow-border)" strokeWidth="1.5" />
        <path d="M 358 98 C 392 98, 400 46, 440 46" fill="none" stroke="var(--allow-dot)" strokeWidth="1.5" className="flow-dash" />

        <path d="M 358 124 L 440 124" fill="none" stroke="var(--pause-border)" strokeWidth="1.5" />
        <path d="M 358 124 L 440 124" fill="none" stroke="var(--pause-dot)" strokeWidth="1.5" className="flow-dash" />

        {/* BLOCK path — stopped before tool */}
        <path d="M 358 150 C 386 150, 392 202, 412 202" fill="none" stroke="var(--block-dot)" strokeWidth="1.5" />
        <line x1="416" y1="202" x2="440" y2="202" stroke="var(--border)" strokeWidth="1.5" strokeDasharray="3 3" />
        <line x1="412" y1="193" x2="412" y2="211" stroke="var(--block-dot)" strokeWidth="2" />

        {/* Agent nodes */}
        {[
          { y: 27, name: "support-agent", sub: "orders & refunds" },
          { y: 105, name: "ops-agent", sub: "stock & email" },
          { y: 183, name: "billing-agent", sub: "ledger tools" },
        ].map((agent) => (
          <g key={agent.name} transform={`translate(10, ${agent.y})`}>
            <rect width="130" height="38" rx="6" fill="var(--bg-subtle)" stroke="var(--border)" strokeWidth="1" />
            <text x="11" y="17" fontSize="11.5" fontWeight="600" fill="var(--text-primary)" fontFamily="ui-monospace, monospace">
              {agent.name}
            </text>
            <text x="11" y="30" fontSize="10.5" fill="var(--text-secondary)" fontFamily="Inter, system-ui, sans-serif">
              {agent.sub}
            </text>
          </g>
        ))}

        {/* Central Gateway */}
        <g transform="translate(222, 56)">
          <rect width="136" height="136" rx="8" fill="var(--bg-surface)" stroke="var(--text-primary)" strokeWidth="1.25" />
          <rect x="0" y="0" width="136" height="4" rx="2" fill="var(--accent)" />
          <text x="68" y="36" textAnchor="middle" fontSize="13" fontWeight="600" fill="var(--text-primary)" fontFamily="Inter, system-ui, sans-serif">
            AegisFlow
          </text>
          <text x="68" y="53" textAnchor="middle" fontSize="11" fill="var(--text-secondary)" fontFamily="Inter, system-ui, sans-serif">
            Gateway
          </text>
          <line x1="16" y1="68" x2="120" y2="68" stroke="var(--border)" strokeWidth="1" />
          <text x="68" y="86" textAnchor="middle" fontSize="11" fill="var(--text-secondary)" fontFamily="Inter, system-ui, sans-serif">
            Policy rules
          </text>
          <text x="68" y="103" textAnchor="middle" fontSize="11" fill="var(--text-secondary)" fontFamily="Inter, system-ui, sans-serif">
            Injection signals
          </text>
          <text x="68" y="120" textAnchor="middle" fontSize="11" fill="var(--text-secondary)" fontFamily="Inter, system-ui, sans-serif">
            State snapshots
          </text>
        </g>

        {/* Decision Markers */}
        <g transform="translate(372, 48)">
          <rect width="54" height="20" rx="4" fill="var(--allow-bg)" stroke="var(--allow-border)" strokeWidth="1" />
          <text x="27" y="13.5" textAnchor="middle" fontSize="10" fontWeight="600" fill="var(--allow-fg)" fontFamily="Inter, system-ui, sans-serif">
            ALLOW
          </text>
        </g>

        <g transform="translate(372, 114)">
          <rect width="54" height="20" rx="4" fill="var(--pause-bg)" stroke="var(--pause-border)" strokeWidth="1" />
          <text x="27" y="13.5" textAnchor="middle" fontSize="10" fontWeight="600" fill="var(--pause-fg)" fontFamily="Inter, system-ui, sans-serif">
            PAUSE
          </text>
        </g>

        <g transform="translate(366, 174)">
          <rect width="54" height="20" rx="4" fill="var(--block-bg)" stroke="var(--block-border)" strokeWidth="1" />
          <text x="27" y="13.5" textAnchor="middle" fontSize="10" fontWeight="600" fill="var(--block-fg)" fontFamily="Inter, system-ui, sans-serif">
            BLOCK
          </text>
        </g>

        {/* Tool nodes */}
        <g transform="translate(440, 27)">
          <rect width="130" height="38" rx="6" fill="var(--bg-subtle)" stroke="var(--border)" strokeWidth="1" />
          <text x="11" y="17" fontSize="11.5" fontWeight="600" fill="var(--text-primary)" fontFamily="ui-monospace, monospace">
            get_order
          </text>
          <text x="11" y="30" fontSize="10.5" fill="var(--allow-fg)" fontFamily="Inter, system-ui, sans-serif">
            runs with snapshot
          </text>
        </g>

        <g transform="translate(440, 105)">
          <rect width="130" height="38" rx="6" fill="var(--bg-subtle)" stroke="var(--border)" strokeWidth="1" />
          <text x="11" y="17" fontSize="11.5" fontWeight="600" fill="var(--text-primary)" fontFamily="ui-monospace, monospace">
            send_email
          </text>
          <text x="11" y="30" fontSize="10.5" fill="var(--pause-fg)" fontFamily="Inter, system-ui, sans-serif">
            held for review
          </text>
        </g>

        <g transform="translate(440, 183)">
          <rect width="130" height="38" rx="6" fill="var(--bg-subtle)" stroke="var(--block-border)" strokeWidth="1" strokeDasharray="3 3" />
          <text x="11" y="17" fontSize="11.5" fontWeight="600" fill="var(--text-secondary)" fontFamily="ui-monospace, monospace">
            drop_table
          </text>
          <text x="11" y="30" fontSize="10.5" fill="var(--block-fg)" fontFamily="Inter, system-ui, sans-serif">
            stopped at gate
          </text>
        </g>
      </svg>

      {/* Mobile compact vertical stack */}
      <svg
        viewBox="0 0 320 272"
        className="block sm:hidden w-full h-auto"
        role="img"
        aria-label="Vertical diagram showing AI agents routing tool requests through one AegisFlow gateway."
      >
        {[
          { x: 6, label: "support-agent" },
          { x: 112, label: "ops-agent" },
          { x: 218, label: "billing-agent" },
        ].map((a) => (
          <g key={a.label} transform={`translate(${a.x}, 8)`}>
            <rect width="96" height="30" rx="5" fill="var(--bg-subtle)" stroke="var(--border)" strokeWidth="1" />
            <text x="48" y="19" textAnchor="middle" fontSize="10.5" fontWeight="600" fill="var(--text-primary)" fontFamily="ui-monospace, monospace">
              {a.label}
            </text>
          </g>
        ))}

        <path d="M 54 38 L 120 92" fill="none" stroke="var(--accent)" strokeWidth="1.5" className="flow-dash" />
        <path d="M 160 38 L 160 92" fill="none" stroke="var(--accent)" strokeWidth="1.5" className="flow-dash" />
        <path d="M 266 38 L 200 92" fill="none" stroke="var(--accent)" strokeWidth="1.5" className="flow-dash" />

        <g transform="translate(24, 92)">
          <rect width="272" height="52" rx="6" fill="var(--bg-surface)" stroke="var(--text-primary)" strokeWidth="1.25" />
          <rect x="0" y="0" width="272" height="3" rx="1.5" fill="var(--accent)" />
          <text x="136" y="23" textAnchor="middle" fontSize="12" fontWeight="600" fill="var(--text-primary)" fontFamily="Inter, system-ui, sans-serif">
            AegisFlow Gateway
          </text>
          <text x="136" y="40" textAnchor="middle" fontSize="10.5" fill="var(--text-secondary)" fontFamily="Inter, system-ui, sans-serif">
            Policy rules · Injection signals · Snapshots
          </text>
        </g>

        <path d="M 70 144 L 54 224" fill="none" stroke="var(--allow-dot)" strokeWidth="1.5" className="flow-dash" />
        <path d="M 160 144 L 160 224" fill="none" stroke="var(--pause-dot)" strokeWidth="1.5" className="flow-dash" />
        <path d="M 250 144 L 266 204" fill="none" stroke="var(--block-dot)" strokeWidth="1.5" />
        <line x1="256" y1="204" x2="276" y2="204" stroke="var(--block-dot)" strokeWidth="2" />

        <g transform="translate(28, 168)">
          <rect width="52" height="19" rx="4" fill="var(--allow-bg)" stroke="var(--allow-border)" strokeWidth="1" />
          <text x="26" y="13" textAnchor="middle" fontSize="9.5" fontWeight="600" fill="var(--allow-fg)">ALLOW</text>
        </g>
        <g transform="translate(134, 168)">
          <rect width="52" height="19" rx="4" fill="var(--pause-bg)" stroke="var(--pause-border)" strokeWidth="1" />
          <text x="26" y="13" textAnchor="middle" fontSize="9.5" fontWeight="600" fill="var(--pause-fg)">PAUSE</text>
        </g>
        <g transform="translate(232, 168)">
          <rect width="52" height="19" rx="4" fill="var(--block-bg)" stroke="var(--block-border)" strokeWidth="1" />
          <text x="26" y="13" textAnchor="middle" fontSize="9.5" fontWeight="600" fill="var(--block-fg)">BLOCK</text>
        </g>

        <g transform="translate(6, 224)">
          <rect width="96" height="36" rx="5" fill="var(--bg-subtle)" stroke="var(--border)" strokeWidth="1" />
          <text x="48" y="16" textAnchor="middle" fontSize="10.5" fontWeight="600" fill="var(--text-primary)" fontFamily="ui-monospace, monospace">
            get_order
          </text>
          <text x="48" y="29" textAnchor="middle" fontSize="9.5" fill="var(--allow-fg)">ran</text>
        </g>
        <g transform="translate(112, 224)">
          <rect width="96" height="36" rx="5" fill="var(--bg-subtle)" stroke="var(--border)" strokeWidth="1" />
          <text x="48" y="16" textAnchor="middle" fontSize="10.5" fontWeight="600" fill="var(--text-primary)" fontFamily="ui-monospace, monospace">
            send_email
          </text>
          <text x="48" y="29" textAnchor="middle" fontSize="9.5" fill="var(--pause-fg)">held</text>
        </g>
        <g transform="translate(218, 224)">
          <rect width="96" height="36" rx="5" fill="var(--bg-subtle)" stroke="var(--block-border)" strokeWidth="1" strokeDasharray="3 3" />
          <text x="48" y="16" textAnchor="middle" fontSize="10.5" fontWeight="600" fill="var(--text-secondary)" fontFamily="ui-monospace, monospace">
            drop_table
          </text>
          <text x="48" y="29" textAnchor="middle" fontSize="9.5" fill="var(--block-fg)">stopped</text>
        </g>
      </svg>
    </div>
  );
}
