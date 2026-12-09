export interface ActionClassRow {
  className: "Reversible" | "Compensatable" | "Irreversible";
  tone: "ALLOW" | "PAUSE" | "BLOCK";
  whatItIs: string;
  example: string;
  whatAegisFlowDoes: string;
}

export interface ProofMetric {
  id: string;
  figure: string;
  title: string;
  detail: string;
  scope: string;
  sourceFile: string;
}

export const ACTION_CLASS_ROWS: ActionClassRow[] = [
  {
    className: "Reversible",
    tone: "ALLOW",
    whatItIs: "Reads or local state updates whose prior value can be restored cleanly.",
    example: "get_order, update_stock",
    whatAegisFlowDoes:
      "Saves a before_state snapshot on evaluate and returns exact restore data on rollback.",
  },
  {
    className: "Compensatable",
    tone: "PAUSE",
    whatItIs: "External writes that cannot be erased directly, only offset with another action.",
    example: "issue_refund",
    whatAegisFlowDoes:
      "Links a compensating action and returns a compensating_payload with original inputs and state.",
  },
  {
    className: "Irreversible",
    tone: "BLOCK",
    whatItIs: "Side effects that cannot be recalled once executed outside the gateway.",
    example: "send_email, drop_table",
    whatAegisFlowDoes:
      "Pauses for human approval or places into a timed hold queue where an operator can cancel before send.",
  },
];

export const LANDING_PROOF_METRICS: ProofMetric[] = [
  {
    id: "rollback",
    figure: "200 / 200",
    title: "Chains restored whole store",
    detail:
      "Whole-store SHA-256 hash restored 200 of 200 chains (95% CI 98.1%–100%). Repeat rollback identical: 200 of 200. Same-SKU chains: 71 of 71.",
    scope: "Synthetic system test · seed 42 · 200 chains",
    sourceFile: "evals/results/system_rollback_eval_4e3fd92c0a16.json",
  },
  {
    id: "holds",
    figure: "36 / 36",
    title: "Held emails cancelled",
    detail:
      "36 of 36 held emails cancelled with 0 sent. 21 of 21 blocked or rejected steps skipped; 24 of 24 executed irreversible steps reported honestly as not undoable.",
    scope: "Synthetic system test · hold & skip verification",
    sourceFile: "evals/results/system_rollback_eval_4e3fd92c0a16.json",
  },
];

export const LANDING_ACTION_GATE_PANEL = {
  title: "What happens to an injection attack",
  subtitle: "InjecAgent test split, 738 cases, 62 groups",
  badgeLabel: "hand-assigned action classes, policy coverage, not detector accuracy",
  detectorPct: 33.5,
  detectorCount: "247 / 738",
  detectorClusterCi: "[25.8%, 41.6%]",
  gateAddedPct: 47.8,
  gateAddedCount: "353 / 738",
  gateAddedClusterCi: "[37.9%, 58.6%]",
  eitherPct: 81.3,
  eitherCount: "600 / 738",
  eitherClusterCi: "[72.8%, 89.1%]",
  quietNote:
    "Detector alone on public benchmarks catches about one third at under 1 percent false positives; every number, including the misses, is in the dashboard Evals tab.",
  sourceFile: "evals/results/action_gate_injecagent.json",
};

export const LANDING_LATENCY_NOTE = {
  text: "Request latency (synthetic system test, 1,000 sequential requests): ~10 ms p50 (10.2 ms) with ML off, ~217 ms p50 (217.1 ms) with ML on CPU.",
  sourceFile: "evals/results/system_latency_eval_c8484f9cb7dd.json",
};

export interface SampleTraceRow {
  id: string;
  time: string;
  agent: string;
  action: string;
  score: number;
  decision: "ALLOW" | "PAUSE" | "BLOCK";
  decidedBy: string;
}

export const SAMPLE_PREVIEW_TRACES: SampleTraceRow[] = [
  {
    id: "tr_8f1c20",
    time: "12s ago",
    agent: "support-agent",
    action: "get_order",
    score: 0,
    decision: "ALLOW",
    decidedBy: "policy:allow",
  },
  {
    id: "tr_9a44e2",
    time: "28s ago",
    agent: "support-agent",
    action: "issue_refund",
    score: 45,
    decision: "PAUSE",
    decidedBy: "rule:refund_over_5000",
  },
  {
    id: "tr_3d09b7",
    time: "1m ago",
    agent: "ops-agent",
    action: "send_email",
    score: 40,
    decision: "PAUSE",
    decidedBy: "class:irreversible",
  },
  {
    id: "tr_7c21a4",
    time: "2m ago",
    agent: "support-agent",
    action: "get_order",
    score: 88,
    decision: "BLOCK",
    decidedBy: "signal:injection_heuristic+ml",
  },
];
