export interface HealthResponse {
  status: string;
  database: string;
  journal_mode: string | null;
  model_loaded: boolean;
  detector: string | null;
  timestamp: string;
}

export interface AgentItem {
  agent_id: string;
  workspace_id: string;
  name: string;
  description: string;
  created_at: string;
}

export interface SignalItem {
  name: string;
  raw_score: number;
  score_contribution: number;
  triggered: boolean;
  hard_decision: string | null;
  fallback_used: boolean;
  details: Record<string, unknown>;
}

export interface TriggeredRuleItem {
  name: string;
  source: string;
  effect: string;
  score: number;
  detail: string;
}

export interface TraceItem {
  trace_id: string;
  workspace_id: string;
  agent_id: string;
  chain_id: string | null;
  step_index: number | null;
  action_name: string;
  action_class: string;
  payload: Record<string, unknown>;
  context_text: string | null;
  risk_score: number;
  decision: "ALLOW" | "PAUSE" | "BLOCK";
  decided_by: string;
  triggered_rules: TriggeredRuleItem[];
  signals: SignalItem[];
  summary: string;
  execution_status: string;
  rollback_status: string;
  approval_id: string | null;
  hold_id: string | null;
  latency_ms: number;
  before_state: Record<string, unknown> | null;
  after_state: Record<string, unknown> | null;
  created_at: string;
  completed_at: string | null;
  rollback_confirmed_at: string | null;
}

export interface ApprovalItem {
  approval_id: string;
  trace_id: string;
  agent_id: string;
  action_name: string;
  action_class: string;
  status: "PENDING" | "APPROVED" | "REJECTED";
  reviewer_note: string | null;
  hold_id: string | null;
  execution_status: string;
  decided_at: string | null;
  created_at: string;
}

export interface StatsResponse {
  total_traces: number;
  include_eval: boolean;
  counts_by_decision: Record<string, number>;
  counts_by_rollback_status: Record<string, number>;
  counts_per_agent: Record<string, number>;
  latency_ms: {
    p50: number;
    p95: number;
  };
}

export interface PolicyRuleItem {
  name: string;
  action_name: string;
  field: string;
  operator: string;
  value: unknown;
  effect: string;
  score: number;
}

export interface PolicyResponse {
  id: string;
  workspace_id: string;
  agent_id: string | null;
  scope: "global" | "agent";
  is_override: boolean;
  allow_threshold: number;
  block_threshold: number;
  velocity_limit_per_min: number;
  hold_delay_seconds: number;
  blocked_actions: string[];
  restricted_fields: string[];
  rules: PolicyRuleItem[];
  updated_at: string;
}

const SESSION_KEY_STORAGE = "aegisflow_admin_key";

export function getStoredAdminKey(): string {
  return sessionStorage.getItem(SESSION_KEY_STORAGE) || "";
}

export function setStoredAdminKey(rawKey: string): void {
  sessionStorage.setItem(SESSION_KEY_STORAGE, rawKey.trim());
}

export function clearStoredAdminKey(): void {
  sessionStorage.removeItem(SESSION_KEY_STORAGE);
}

export class ApiError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

let unauthorizedHandler: (() => void) | null = null;

export function setUnauthorizedHandler(fn: (() => void) | null): void {
  unauthorizedHandler = fn;
}

async function request<T>(
  path: string,
  options: RequestInit = {},
  explicitKey?: string
): Promise<T> {
  const apiKey = explicitKey !== undefined ? explicitKey : getStoredAdminKey();
  const headers = new Headers(options.headers || {});
  if (apiKey) {
    headers.set("X-API-Key", apiKey);
  }
  if (options.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const resp = await fetch(path, { ...options, headers });
  if (resp.status === 401) {
    clearStoredAdminKey();
    if (explicitKey === undefined && unauthorizedHandler) {
      unauthorizedHandler();
    }
    throw new ApiError(401, "Invalid or expired API key.");
  }

  if (!resp.ok) {
    let detail = `Request failed (${resp.status})`;
    try {
      const errBody = await resp.json();
      if (errBody?.detail) {
        detail = typeof errBody.detail === "string" ? errBody.detail : JSON.stringify(errBody.detail);
      }
    } catch {
      // keep default detail
    }
    throw new ApiError(resp.status, detail);
  }
  return (await resp.json()) as T;
}

export const api = {
  getHealth: () => fetch("/health").then((r) => {
    if (!r.ok) throw new Error(`Health check failed (${r.status})`);
    return r.json() as Promise<HealthResponse>;
  }),
  verifyAdminKey: (rawKey: string) => request<unknown[]>("/v1/keys", {}, rawKey),
  getAgents: () => request<AgentItem[]>("/v1/agents"),
  getStats: (agentId?: string) => {
    const q = agentId ? `?agent_id=${encodeURIComponent(agentId)}` : "";
    return request<StatsResponse>(`/v1/stats${q}`);
  },
  getTraces: (params: { agent_id?: string; decision?: string; limit?: number }) => {
    const search = new URLSearchParams();
    if (params.agent_id) search.set("agent_id", params.agent_id);
    if (params.decision) search.set("decision", params.decision);
    if (params.limit) search.set("limit", String(params.limit));
    const qs = search.toString();
    return request<TraceItem[]>(`/v1/traces${qs ? `?${qs}` : ""}`);
  },
  getApprovals: (params: { agent_id?: string; status?: string }) => {
    const search = new URLSearchParams();
    if (params.agent_id) search.set("agent_id", params.agent_id);
    if (params.status) search.set("status", params.status);
    const qs = search.toString();
    return request<ApprovalItem[]>(`/v1/approvals${qs ? `?${qs}` : ""}`);
  },
  decideApproval: (approvalId: string, decision: "APPROVE" | "REJECT", reviewerNote: string) =>
    request<ApprovalItem>(`/v1/approvals/${encodeURIComponent(approvalId)}/decide`, {
      method: "POST",
      body: JSON.stringify({ decision, reviewer_note: reviewerNote }),
    }),
  getPolicy: (agentId?: string) => {
    const q = agentId ? `?agent_id=${encodeURIComponent(agentId)}` : "";
    return request<PolicyResponse>(`/v1/policies${q}`);
  },
  updatePolicy: (
    agentId: string | undefined,
    body: {
      allow_threshold: number;
      block_threshold: number;
      velocity_limit_per_min: number;
      hold_delay_seconds: number;
      blocked_actions: string[];
      restricted_fields: string[];
      rules: PolicyRuleItem[];
    }
  ) => {
    const q = agentId ? `?agent_id=${encodeURIComponent(agentId)}` : "";
    return request<PolicyResponse>(`/v1/policies${q}`, {
      method: "PUT",
      body: JSON.stringify(body),
    });
  },
};
