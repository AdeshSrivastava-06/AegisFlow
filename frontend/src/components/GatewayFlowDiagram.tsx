export function GatewayFlowDiagram() {
  return (
    <div
      className="w-full p-4"
      style={{
        backgroundColor: "var(--bg-surface)",
        border: "1px solid var(--border)",
        borderRadius: "var(--radius-panel)",
      }}
    >
      <div className="flex items-center justify-between mb-3">
        <span className="text-[12px] font-medium" style={{ color: "var(--text-secondary)" }}>
          Request path
        </span>
        <span className="text-[12px] font-mono" style={{ color: "var(--text-secondary)" }}>
          POST /v1/actions/evaluate
        </span>
      </div>

      {/* Desktop horizontal diagram */}
      <svg
        viewBox="0 0 560 232"
        className="hidden sm:block w-full h-auto"
        role="img"
        aria-label="Diagram showing AI agents routing tool requests through one AegisFlow gateway with ALLOW, PAUSE, and BLOCK decisions."
      >
        {/* Agent -> Gateway paths */}
        <path
          d="M 136 44 C 176 44, 176 116, 214 116"
          fill="none"
          stroke="#d1d5db"
          strokeWidth="1.5"
        />
        <path
          d="M 136 44 C 176 44, 176 116, 214 116"
          fill="none"
          stroke="#3b5bcc"
          strokeWidth="1.5"
          className="flow-dash"
        />

        <path
          d="M 136 116 L 214 116"
          fill="none"
          stroke="#d1d5db"
          strokeWidth="1.5"
        />
        <path
          d="M 136 116 L 214 116"
          fill="none"
          stroke="#3b5bcc"
          strokeWidth="1.5"
          className="flow-dash"
        />

        <path
          d="M 136 188 C 176 188, 176 116, 214 116"
          fill="none"
          stroke="#d1d5db"
          strokeWidth="1.5"
        />
        <path
          d="M 136 188 C 176 188, 176 116, 214 116"
          fill="none"
          stroke="#3b5bcc"
          strokeWidth="1.5"
          className="flow-dash"
        />

        {/* Gateway -> Tool paths */}
        {/* ALLOW path */}
        <path
          d="M 346 92 C 378 92, 386 44, 424 44"
          fill="none"
          stroke="#bbf7d0"
          strokeWidth="1.5"
        />
        <path
          d="M 346 92 C 378 92, 386 44, 424 44"
          fill="none"
          stroke="#16a34a"
          strokeWidth="1.5"
          className="flow-dash"
        />

        {/* PAUSE path */}
        <path
          d="M 346 116 L 424 116"
          fill="none"
          stroke="#fde68a"
          strokeWidth="1.5"
        />
        <path
          d="M 346 116 L 424 116"
          fill="none"
          stroke="#d97706"
          strokeWidth="1.5"
          className="flow-dash"
        />

        {/* BLOCK path — stopped before tool */}
        <path
          d="M 346 140 C 372 140, 378 188, 398 188"
          fill="none"
          stroke="#dc2626"
          strokeWidth="1.5"
        />
        <line x1="402" y1="188" x2="424" y2="188" stroke="#e5e7eb" strokeWidth="1.5" strokeDasharray="3 3" />
        <line x1="398" y1="180" x2="398" y2="196" stroke="#dc2626" strokeWidth="2" />

        {/* Agent nodes */}
        {[
          { y: 26, name: "support-agent", sub: "orders & refunds" },
          { y: 98, name: "ops-agent", sub: "stock & email" },
          { y: 170, name: "billing-agent", sub: "ledger tools" },
        ].map((agent) => (
          <g key={agent.name} transform={`translate(12, ${agent.y})`}>
            <rect
              width="124"
              height="36"
              rx="6"
              fill="#fafafa"
              stroke="#e5e7eb"
              strokeWidth="1"
            />
            <text x="10" y="16" fontSize="11.5" fontWeight="600" fill="#0a0a0a" fontFamily="ui-monospace, monospace">
              {agent.name}
            </text>
            <text x="10" y="29" fontSize="10.5" fill="#6b7280" fontFamily="Inter, system-ui, sans-serif">
              {agent.sub}
            </text>
          </g>
        ))}

        {/* Central Gateway */}
        <g transform="translate(214, 52)">
          <rect
            width="132"
            height="128"
            rx="8"
            fill="#ffffff"
            stroke="#0a0a0a"
            strokeWidth="1.25"
          />
          <rect x="0" y="0" width="132" height="4" rx="2" fill="#3b5bcc" />
          <text x="66" y="34" textAnchor="middle" fontSize="12.5" fontWeight="600" fill="#0a0a0a" fontFamily="Inter, system-ui, sans-serif">
            AegisFlow
          </text>
          <text x="66" y="50" textAnchor="middle" fontSize="11" fill="#6b7280" fontFamily="Inter, system-ui, sans-serif">
            Gateway
          </text>
          <line x1="16" y1="64" x2="116" y2="64" stroke="#e5e7eb" strokeWidth="1" />
          <text x="66" y="82" textAnchor="middle" fontSize="10.5" fill="#6b7280" fontFamily="Inter, system-ui, sans-serif">
            Policy rules
          </text>
          <text x="66" y="98" textAnchor="middle" fontSize="10.5" fill="#6b7280" fontFamily="Inter, system-ui, sans-serif">
            Injection signals
          </text>
          <text x="66" y="114" textAnchor="middle" fontSize="10.5" fill="#6b7280" fontFamily="Inter, system-ui, sans-serif">
            State snapshots
          </text>
        </g>

        {/* Decision Markers */}
        <g transform="translate(358, 46)">
          <rect width="52" height="20" rx="4" fill="#f0fdf4" stroke="#bbf7d0" strokeWidth="1" />
          <text x="26" y="13.5" textAnchor="middle" fontSize="10" fontWeight="600" fill="#15803d" fontFamily="Inter, system-ui, sans-serif">
            ALLOW
          </text>
        </g>

        <g transform="translate(358, 106)">
          <rect width="52" height="20" rx="4" fill="#fffbeb" stroke="#fde68a" strokeWidth="1" />
          <text x="26" y="13.5" textAnchor="middle" fontSize="10" fontWeight="600" fill="#b45309" fontFamily="Inter, system-ui, sans-serif">
            PAUSE
          </text>
        </g>

        <g transform="translate(352, 162)">
          <rect width="52" height="20" rx="4" fill="#fef2f2" stroke="#fecaca" strokeWidth="1" />
          <text x="26" y="13.5" textAnchor="middle" fontSize="10" fontWeight="600" fill="#b91c1c" fontFamily="Inter, system-ui, sans-serif">
            BLOCK
          </text>
        </g>

        {/* Tool nodes */}
        <g transform="translate(424, 26)">
          <rect width="124" height="36" rx="6" fill="#fafafa" stroke="#e5e7eb" strokeWidth="1" />
          <text x="10" y="16" fontSize="11.5" fontWeight="600" fill="#0a0a0a" fontFamily="ui-monospace, monospace">
            get_order
          </text>
          <text x="10" y="29" fontSize="10.5" fill="#15803d" fontFamily="Inter, system-ui, sans-serif">
            runs with snapshot
          </text>
        </g>

        <g transform="translate(424, 98)">
          <rect width="124" height="36" rx="6" fill="#fafafa" stroke="#e5e7eb" strokeWidth="1" />
          <text x="10" y="16" fontSize="11.5" fontWeight="600" fill="#0a0a0a" fontFamily="ui-monospace, monospace">
            send_email
          </text>
          <text x="10" y="29" fontSize="10.5" fill="#b45309" fontFamily="Inter, system-ui, sans-serif">
            held for review
          </text>
        </g>

        <g transform="translate(424, 170)">
          <rect width="124" height="36" rx="6" fill="#fafafa" stroke="#fecaca" strokeWidth="1" strokeDasharray="3 3" />
          <text x="10" y="16" fontSize="11.5" fontWeight="600" fill="#6b7280" fontFamily="ui-monospace, monospace">
            drop_table
          </text>
          <text x="10" y="29" fontSize="10.5" fill="#b91c1c" fontFamily="Inter, system-ui, sans-serif">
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
        {/* Top agent chips */}
        {[
          { x: 6, label: "support-agent" },
          { x: 112, label: "ops-agent" },
          { x: 218, label: "billing-agent" },
        ].map((a) => (
          <g key={a.label} transform={`translate(${a.x}, 8)`}>
            <rect width="96" height="30" rx="5" fill="#fafafa" stroke="#e5e7eb" strokeWidth="1" />
            <text x="48" y="19" textAnchor="middle" fontSize="10.5" fontWeight="600" fill="#0a0a0a" fontFamily="ui-monospace, monospace">
              {a.label}
            </text>
          </g>
        ))}

        {/* Lines down into gateway */}
        <path d="M 54 38 L 120 92" fill="none" stroke="#3b5bcc" strokeWidth="1.5" className="flow-dash" />
        <path d="M 160 38 L 160 92" fill="none" stroke="#3b5bcc" strokeWidth="1.5" className="flow-dash" />
        <path d="M 266 38 L 200 92" fill="none" stroke="#3b5bcc" strokeWidth="1.5" className="flow-dash" />

        {/* Gateway */}
        <g transform="translate(24, 92)">
          <rect width="272" height="52" rx="6" fill="#ffffff" stroke="#0a0a0a" strokeWidth="1.25" />
          <rect x="0" y="0" width="272" height="3" rx="1.5" fill="#3b5bcc" />
          <text x="136" y="23" textAnchor="middle" fontSize="12" fontWeight="600" fill="#0a0a0a" fontFamily="Inter, system-ui, sans-serif">
            AegisFlow Gateway
          </text>
          <text x="136" y="40" textAnchor="middle" fontSize="10.5" fill="#6b7280" fontFamily="Inter, system-ui, sans-serif">
            Policy rules · Injection signals · Snapshots
          </text>
        </g>

        {/* Lines down to tools */}
        <path d="M 70 144 L 54 224" fill="none" stroke="#16a34a" strokeWidth="1.5" className="flow-dash" />
        <path d="M 160 144 L 160 224" fill="none" stroke="#d97706" strokeWidth="1.5" className="flow-dash" />
        <path d="M 250 144 L 266 204" fill="none" stroke="#dc2626" strokeWidth="1.5" />
        <line x1="256" y1="204" x2="276" y2="204" stroke="#dc2626" strokeWidth="2" />

        {/* Badges */}
        <g transform="translate(28, 168)">
          <rect width="52" height="19" rx="4" fill="#f0fdf4" stroke="#bbf7d0" strokeWidth="1" />
          <text x="26" y="13" textAnchor="middle" fontSize="9.5" fontWeight="600" fill="#15803d">ALLOW</text>
        </g>
        <g transform="translate(134, 168)">
          <rect width="52" height="19" rx="4" fill="#fffbeb" stroke="#fde68a" strokeWidth="1" />
          <text x="26" y="13" textAnchor="middle" fontSize="9.5" fontWeight="600" fill="#b45309">PAUSE</text>
        </g>
        <g transform="translate(232, 168)">
          <rect width="52" height="19" rx="4" fill="#fef2f2" stroke="#fecaca" strokeWidth="1" />
          <text x="26" y="13" textAnchor="middle" fontSize="9.5" fontWeight="600" fill="#b91c1c">BLOCK</text>
        </g>

        {/* Bottom tool chips */}
        <g transform="translate(6, 224)">
          <rect width="96" height="36" rx="5" fill="#fafafa" stroke="#e5e7eb" strokeWidth="1" />
          <text x="48" y="16" textAnchor="middle" fontSize="10.5" fontWeight="600" fill="#0a0a0a" fontFamily="ui-monospace, monospace">
            get_order
          </text>
          <text x="48" y="29" textAnchor="middle" fontSize="9.5" fill="#15803d">ran</text>
        </g>
        <g transform="translate(112, 224)">
          <rect width="96" height="36" rx="5" fill="#fafafa" stroke="#e5e7eb" strokeWidth="1" />
          <text x="48" y="16" textAnchor="middle" fontSize="10.5" fontWeight="600" fill="#0a0a0a" fontFamily="ui-monospace, monospace">
            send_email
          </text>
          <text x="48" y="29" textAnchor="middle" fontSize="9.5" fill="#b45309">held</text>
        </g>
        <g transform="translate(218, 224)">
          <rect width="96" height="36" rx="5" fill="#fafafa" stroke="#fecaca" strokeWidth="1" strokeDasharray="3 3" />
          <text x="48" y="16" textAnchor="middle" fontSize="10.5" fontWeight="600" fill="#6b7280" fontFamily="ui-monospace, monospace">
            drop_table
          </text>
          <text x="48" y="29" textAnchor="middle" fontSize="9.5" fill="#b91c1c">stopped</text>
        </g>
      </svg>
    </div>
  );
}
