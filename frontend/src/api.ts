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

export interface ChainSummaryItem {
  chain_id: string;
  agent_id: string;
  agent_ids: string[];
  step_count: number;
  first_at: string;
  last_at: string;
  has_failed_step: boolean;
  rollback_state: string;
}

export interface ChainStepItem {
  trace_id: string;
  agent_id: string;
  step_index: number | null;
  action_name: string;
  action_class: string;
  decision: "ALLOW" | "PAUSE" | "BLOCK";
  execution_status: string;
  rollback_status: string;
  approval_id: string | null;
  hold_id: string | null;
  created_at: string;
  completed_at: string | null;
  rollback_confirmed_at: string | null;
}

export interface ChainDetailResponse {
  chain_id: string;
  steps: ChainStepItem[];
}

export interface RollbackResultItem {
  trace_id: string;
  agent_id: string;
  step_index: number | null;
  action_name: string;
  action_class: string;
  execution_status: string;
  rollback_status: string;
  outcome: string;
  already_processed: boolean;
  effect_uncertain: boolean;
  message: string;
  before_state: Record<string, unknown> | null;
  after_state: Record<string, unknown> | null;
  compensating_action: string | null;
  compensating_payload: Record<string, unknown> | null;
  rollback_confirmed_at: string | null;
}

export interface ChainRollbackResponse {
  chain_id: string;
  results: RollbackResultItem[];
}

export interface RollbackConfirmResponse {
  trace_id: string;
  rollback_status: string;
  rollback_confirmed_at: string;
}

export interface HoldItem {
  hold_id: string;
  trace_id: string;
  approval_id: string;
  agent_id: string;
  action_name: string;
  status: "HELD" | "READY_TO_EXECUTE" | "HELD_AND_CANCELLED" | "EXECUTED";
  seconds_remaining: number;
  expires_at: string;
  cancelled_at: string | null;
  released_at: string | null;
  executed_at: string | null;
  created_at: string;
}

export interface EvalRunItem {
  id: string;
  run_type: string;
  dataset_name: string;
  source: string;
  data_origin: string;
  sample_count: number;
  possible_leakage: boolean;
  metrics_json: Record<string, unknown>;
  created_at: string;
}

export interface EvalComparisonResponse {
  per_dataset?: Record<string, Record<string, unknown>>;
  pooled?: Record<string, Record<string, unknown>>;
  v2_comparison?: {
    per_dataset?: Record<string, Record<string, unknown>>;
    pooled?: Record<string, Record<string, unknown>>;
    [key: string]: unknown;
  };
  [key: string]: unknown;
}

export interface ApiKeyItem {
  id: string;
  workspace_id: string;
  name: string;
  role: "admin" | "agent";
  bound_agent_id: string | null;
  key_prefix: string;
  is_active: boolean;
  created_at: string;
}

export interface ApiKeyCreateResponse extends ApiKeyItem {
  raw_key: string;
}

export interface EvaluateResponse {
  trace_id: string;
  decision: "ALLOW" | "PAUSE" | "BLOCK";
  risk_score: number;
  action_class: string;
  decided_by: string;
  triggered_rules: TriggeredRuleItem[];
  signals: SignalItem[];
  summary: string;
  latency_ms: number;
  approval_id: string | null;
  is_eval: boolean;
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
  getStats: (agentId?: string, window?: "1h" | "24h") => {
    const search = new URLSearchParams();
    if (agentId) search.set("agent_id", agentId);
    if (window) search.set("window", window);
    const qs = search.toString();
    return request<StatsResponse>(`/v1/stats${qs ? `?${qs}` : ""}`);
  },
  getTraces: (params: { agent_id?: string; decision?: string; limit?: number; cursor?: string }) => {
    const search = new URLSearchParams();
    if (params.agent_id) search.set("agent_id", params.agent_id);
    if (params.decision) search.set("decision", params.decision);
    if (params.limit) search.set("limit", String(params.limit));
    if (params.cursor) search.set("cursor", params.cursor);
    const qs = search.toString();
    return request<TraceItem[]>(`/v1/traces${qs ? `?${qs}` : ""}`);
  },
  getTracesPage: async (params: {
    agent_id?: string;
    decision?: string;
    limit?: number;
    cursor?: string;
  }): Promise<{ items: TraceItem[]; nextCursor: string | null }> => {
    const search = new URLSearchParams();
    if (params.agent_id) search.set("agent_id", params.agent_id);
    if (params.decision) search.set("decision", params.decision);
    if (params.limit) search.set("limit", String(params.limit));
    if (params.cursor) search.set("cursor", params.cursor);
    const qs = search.toString();
    const apiKey = getStoredAdminKey();
    const headers = new Headers();
    if (apiKey) headers.set("X-API-Key", apiKey);
    const resp = await fetch(`/v1/traces${qs ? `?${qs}` : ""}`, { headers });
    if (resp.status === 401) {
      clearStoredAdminKey();
      if (unauthorizedHandler) unauthorizedHandler();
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
        // keep default
      }
      throw new ApiError(resp.status, detail);
    }
    const items = (await resp.json()) as TraceItem[];
    const nextCursor = resp.headers.get("X-Next-Cursor");
    return { items, nextCursor: nextCursor || null };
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
  getChains: (params?: { agent_id?: string; limit?: number }) => {
    const search = new URLSearchParams();
    if (params?.agent_id) search.set("agent_id", params.agent_id);
    if (params?.limit) search.set("limit", String(params.limit));
    const qs = search.toString();
    return request<ChainSummaryItem[]>(`/v1/chains${qs ? `?${qs}` : ""}`);
  },
  getChain: (chainId: string) =>
    request<ChainDetailResponse>(`/v1/chains/${encodeURIComponent(chainId)}`),
  getTrace: (traceId: string) =>
    request<TraceItem>(`/v1/traces/${encodeURIComponent(traceId)}`),
  rollbackAction: (traceId: string) =>
    request<RollbackResultItem>(`/v1/actions/${encodeURIComponent(traceId)}/rollback`, {
      method: "POST",
    }),
  rollbackChain: (chainId: string) =>
    request<ChainRollbackResponse>(`/v1/chains/${encodeURIComponent(chainId)}/rollback`, {
      method: "POST",
    }),
  confirmRollback: (traceId: string) =>
    request<RollbackConfirmResponse>(`/v1/actions/${encodeURIComponent(traceId)}/rollback/confirm`, {
      method: "POST",
    }),
  getHolds: (params?: { agent_id?: string; status?: string }) => {
    const search = new URLSearchParams();
    if (params?.agent_id) search.set("agent_id", params.agent_id);
    if (params?.status) search.set("status", params.status);
    const qs = search.toString();
    return request<HoldItem[]>(`/v1/holds${qs ? `?${qs}` : ""}`);
  },
  cancelHold: (holdId: string) =>
    request<HoldItem>(`/v1/holds/${encodeURIComponent(holdId)}/cancel`, {
      method: "POST",
    }),
  releaseHold: (holdId: string) =>
    request<HoldItem>(`/v1/holds/${encodeURIComponent(holdId)}/release`, {
      method: "POST",
    }),
  getEvals: (runType?: string) => {
    const q = runType ? `?run_type=${encodeURIComponent(runType)}` : "";
    return request<EvalRunItem[]>(`/v1/evals${q}`);
  },
  getEvalComparison: (version?: "v1" | "v2") => {
    const q = version ? `?version=${encodeURIComponent(version)}` : "";
    return request<EvalComparisonResponse>(`/v1/evals/comparison${q}`);
  },
  createAgent: (body: { agent_id: string; name: string; description?: string }) =>
    request<AgentItem>("/v1/agents", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  getKeys: () => request<ApiKeyItem[]>("/v1/keys"),
  createKey: (body: { name: string; role: "admin" | "agent"; bound_agent_id?: string | null }) =>
    request<ApiKeyCreateResponse>("/v1/keys", {
      method: "POST",
      body: JSON.stringify(body),
    }),
  deactivateKey: (keyId: string) =>
    request<ApiKeyItem>(`/v1/keys/${encodeURIComponent(keyId)}/deactivate`, {
      method: "POST",
    }),
  evaluateAction: (
    body: {
      agent_id: string;
      action_name: string;
      payload: Record<string, unknown>;
      before_state?: Record<string, unknown> | null;
      chain_id?: string | null;
      step_index?: number | null;
      context_text?: string | null;
    },
    explicitKey?: string
  ) =>
    request<EvaluateResponse>(
      "/v1/actions/evaluate",
      {
        method: "POST",
        body: JSON.stringify(body),
      },
      explicitKey
    ),
  completeAction: (
    traceId: string,
    status: "SUCCESS" | "FAILED",
    afterState?: Record<string, unknown> | null,
    explicitKey?: string
  ) =>
    request<{ trace_id: string; execution_status: string; rollback_status: string }>(
      `/v1/actions/${encodeURIComponent(traceId)}/complete`,
      {
        method: "POST",
        body: JSON.stringify({ status, after_state: afterState ?? null }),
      },
      explicitKey
    ),
  rollbackChainWithKey: (chainId: string, explicitKey?: string) =>
    request<ChainRollbackResponse>(
      `/v1/chains/${encodeURIComponent(chainId)}/rollback`,
      { method: "POST" },
      explicitKey
    ),
};
