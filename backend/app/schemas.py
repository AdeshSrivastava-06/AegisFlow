from datetime import datetime
from typing import Any, Literal, Optional
from pydantic import BaseModel, ConfigDict, Field, model_validator


class ApiKeyCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=128)
    role: Literal["admin", "agent"] = "agent"
    bound_agent_id: Optional[str] = None

    @model_validator(mode="after")
    def validate_role_binding(self):
        if self.role == "agent" and not self.bound_agent_id:
            raise ValueError("bound_agent_id is required when role is 'agent'")
        if self.role == "admin" and self.bound_agent_id is not None:
            raise ValueError("bound_agent_id must be omitted when role is 'admin'")
        return self


class ApiKeyResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    workspace_id: str
    name: str
    role: str
    bound_agent_id: Optional[str]
    key_prefix: str
    is_active: bool
    created_at: datetime


class ApiKeyCreateResponse(ApiKeyResponse):
    raw_key: str


class AgentCreate(BaseModel):
    agent_id: str = Field(..., min_length=1, max_length=64)
    name: str = Field(..., min_length=1, max_length=128)
    description: str = ""


class AgentResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    agent_id: str
    workspace_id: str
    name: str
    description: str
    created_at: datetime


class ActionRegistryCreate(BaseModel):
    action_name: str = Field(..., min_length=1, max_length=128)
    action_class: Literal["REVERSIBLE", "COMPENSATABLE", "IRREVERSIBLE"]
    compensating_action: Optional[str] = None
    description: str = ""

    @model_validator(mode="after")
    def validate_compensating(self):
        if self.action_class == "COMPENSATABLE" and not self.compensating_action:
            raise ValueError("compensating_action is required for COMPENSATABLE actions")
        return self


class ActionRegistryResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    action_name: str
    workspace_id: str
    action_class: str
    compensating_action: Optional[str]
    description: str
    created_at: datetime


class PolicyRuleSchema(BaseModel):
    name: str = Field(..., min_length=1, max_length=128)
    action_name: str = Field(..., min_length=1, max_length=128)
    field: str = Field(..., min_length=1, max_length=128)
    operator: Literal["eq", "ne", "gt", "gte", "lt", "lte", "in", "contains", "regex"]
    value: Any
    effect: Literal["ALLOW", "PAUSE", "BLOCK"] = "PAUSE"
    score: int = Field(default=40, ge=0, le=100)


class PolicyUpdate(BaseModel):
    agent_id: Optional[str] = None
    allow_threshold: int = Field(default=35, ge=0, le=100)
    block_threshold: int = Field(default=70, ge=0, le=100)
    velocity_limit_per_min: int = Field(default=60, ge=1)
    hold_delay_seconds: int = Field(default=60, ge=0)
    blocked_actions: list[str] = Field(default_factory=list)
    restricted_fields: list[str] = Field(default_factory=list)
    rules: list[PolicyRuleSchema] = Field(default_factory=list)

    @model_validator(mode="after")
    def validate_thresholds(self):
        if self.allow_threshold > self.block_threshold:
            raise ValueError("allow_threshold must be less than or equal to block_threshold")
        return self


class PolicyResponse(BaseModel):
    id: str
    workspace_id: str
    agent_id: Optional[str]
    scope: Literal["global", "agent"]
    is_override: bool
    allow_threshold: int
    block_threshold: int
    velocity_limit_per_min: int
    hold_delay_seconds: int
    blocked_actions: list[str]
    restricted_fields: list[str]
    rules: list[PolicyRuleSchema]
    updated_at: datetime


class EvaluateRequest(BaseModel):
    agent_id: str = Field(..., min_length=1, max_length=64)
    action_name: str = Field(..., min_length=1, max_length=128)
    payload: dict[str, Any] = Field(default_factory=dict)
    before_state: Optional[dict[str, Any]] = None
    chain_id: Optional[str] = Field(default=None, max_length=64)
    step_index: Optional[int] = Field(default=None, ge=0)
    idempotency_key: Optional[str] = Field(default=None, max_length=128)
    context_text: Optional[str] = None
    eval_mode: bool = False
    eval_skip_velocity: bool = False
    eval_force_reversible: bool = False


class SignalContribution(BaseModel):
    name: str
    raw_score: float = 0.0
    score_contribution: int
    triggered: bool = False
    hard_decision: Optional[str] = None
    fallback_used: bool = False
    details: dict[str, Any] = Field(default_factory=dict)


class TriggeredRule(BaseModel):
    name: str
    source: str
    effect: str
    score: int
    detail: str


class EvaluateResponse(BaseModel):
    trace_id: str
    decision: Literal["ALLOW", "PAUSE", "BLOCK"]
    risk_score: int = Field(..., ge=0, le=100)
    action_class: Literal["REVERSIBLE", "COMPENSATABLE", "IRREVERSIBLE"]
    decided_by: str
    triggered_rules: list[TriggeredRule]
    signals: list[SignalContribution]
    summary: str
    latency_ms: float
    approval_id: Optional[str] = None
    is_eval: bool = False


class TraceResponse(BaseModel):
    trace_id: str
    workspace_id: str
    agent_id: str
    chain_id: Optional[str]
    step_index: Optional[int]
    idempotency_key: Optional[str]
    action_name: str
    action_class: str
    payload: dict[str, Any]
    context_text: Optional[str]
    risk_score: int
    decision: str
    decided_by: str
    triggered_rules: list[TriggeredRule]
    signals: list[SignalContribution]
    summary: str
    execution_status: Literal[
        "PENDING", "APPROVED", "HELD", "BLOCKED", "SUCCESS", "FAILED", "CANCELLED"
    ]
    rollback_status: str
    approval_id: Optional[str]
    hold_id: Optional[str]
    hold_status: Optional[str] = None
    seconds_remaining: Optional[int] = None
    is_eval: bool
    latency_ms: float
    before_state: Optional[dict[str, Any]] = None
    after_state: Optional[dict[str, Any]] = None
    created_at: datetime
    completed_at: Optional[datetime] = None
    rollback_confirmed_at: Optional[datetime] = None


class ApprovalDecideRequest(BaseModel):
    decision: Literal["APPROVE", "REJECT"]
    reviewer_note: str = ""


class ApprovalResponse(BaseModel):
    approval_id: str
    trace_id: str
    agent_id: str
    action_name: str
    action_class: str
    status: Literal["PENDING", "APPROVED", "REJECTED"]
    reviewer_note: Optional[str] = None
    hold_id: Optional[str] = None
    hold_status: Optional[str] = None
    seconds_remaining: Optional[int] = None
    execution_status: Literal[
        "PENDING", "APPROVED", "HELD", "BLOCKED", "SUCCESS", "FAILED", "CANCELLED"
    ]
    decided_at: Optional[datetime] = None
    created_at: datetime


class HoldResponse(BaseModel):
    hold_id: str
    trace_id: str
    approval_id: str
    agent_id: str
    action_name: str
    status: Literal["HELD", "READY_TO_EXECUTE", "HELD_AND_CANCELLED", "EXECUTED"]
    seconds_remaining: int = 0
    expires_at: datetime
    cancelled_at: Optional[datetime] = None
    released_at: Optional[datetime] = None
    executed_at: Optional[datetime] = None
    created_at: datetime


class CompleteRequest(BaseModel):
    status: Literal["SUCCESS", "FAILED"]
    after_state: Optional[dict[str, Any]] = None


class CompleteResponse(BaseModel):
    trace_id: str
    execution_status: Literal["SUCCESS", "FAILED"]
    rollback_status: str
    hold_status: Optional[str] = None
    after_state: Optional[dict[str, Any]] = None
    completed_at: datetime


class RollbackResponse(BaseModel):
    trace_id: str
    agent_id: str
    step_index: Optional[int] = None
    action_name: str
    action_class: str
    execution_status: str
    rollback_status: str
    outcome: str
    already_processed: bool = False
    effect_uncertain: bool = False
    message: str
    before_state: Optional[dict[str, Any]] = None
    after_state: Optional[dict[str, Any]] = None
    compensating_action: Optional[str] = None
    compensating_payload: Optional[dict[str, Any]] = None
    rollback_confirmed_at: Optional[datetime] = None


class RollbackConfirmResponse(BaseModel):
    trace_id: str
    rollback_status: str
    rollback_confirmed_at: datetime


class ChainStepResponse(BaseModel):
    trace_id: str
    agent_id: str
    step_index: Optional[int]
    action_name: str
    action_class: str
    decision: str
    execution_status: str
    rollback_status: str
    approval_id: Optional[str] = None
    hold_id: Optional[str] = None
    created_at: datetime
    completed_at: Optional[datetime] = None
    rollback_confirmed_at: Optional[datetime] = None


class ChainResponse(BaseModel):
    chain_id: str
    steps: list[ChainStepResponse]


class ChainSummaryResponse(BaseModel):
    chain_id: str
    agent_id: str
    agent_ids: list[str]
    step_count: int
    first_at: datetime
    last_at: datetime
    has_failed_step: bool
    rollback_state: str


class ChainRollbackResponse(BaseModel):
    chain_id: str
    results: list[RollbackResponse]


class AuditLogResponse(BaseModel):
    id: str
    workspace_id: str
    trace_id: Optional[str] = None
    chain_id: Optional[str] = None
    actor: str
    event_type: str
    result: str
    details: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime


class LatencyStats(BaseModel):
    p50: float
    p95: float


class StatsBucket(BaseModel):
    bucket_start: datetime
    ALLOW: int = 0
    PAUSE: int = 0
    BLOCK: int = 0
    total: int = 0


class StatsResponse(BaseModel):
    total_traces: int
    include_eval: bool
    window: Optional[str] = None
    counts_by_decision: dict[str, int]
    counts_by_rollback_status: dict[str, int]
    counts_per_agent: dict[str, int]
    latency_ms: LatencyStats
    buckets: list[StatsBucket] = Field(default_factory=list)


class EvalRunResponse(BaseModel):
    id: str
    run_type: str
    dataset_name: str
    source: str
    data_origin: str
    sample_count: int
    possible_leakage: bool
    metrics_json: dict[str, Any]
    created_at: datetime
