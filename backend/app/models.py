from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    JSON,
    String,
    Text,
    UniqueConstraint,
)

from backend.app.database import Base, utc_now


class Workspace(Base):
    __tablename__ = "workspaces"

    id = Column(String(64), primary_key=True)
    name = Column(String(128), nullable=False)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)


class ApiKey(Base):
    __tablename__ = "api_keys"

    id = Column(String(64), primary_key=True)
    workspace_id = Column(String(64), ForeignKey("workspaces.id"), nullable=False, index=True)
    name = Column(String(128), nullable=False)
    role = Column(String(32), nullable=False, default="agent")
    bound_agent_id = Column(String(64), nullable=True)
    key_prefix = Column(String(24), nullable=False)
    key_hash = Column(String(128), unique=True, nullable=False, index=True)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)


class Agent(Base):
    __tablename__ = "agents"

    agent_id = Column(String(64), primary_key=True)
    workspace_id = Column(String(64), ForeignKey("workspaces.id"), nullable=False, index=True)
    name = Column(String(128), nullable=False)
    description = Column(Text, default="", nullable=False)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)


class Policy(Base):
    __tablename__ = "policies"

    id = Column(String(64), primary_key=True)
    workspace_id = Column(String(64), ForeignKey("workspaces.id"), nullable=False, index=True)
    agent_id = Column(String(64), nullable=True, index=True)
    allow_threshold = Column(Integer, default=35, nullable=False)
    block_threshold = Column(Integer, default=70, nullable=False)
    velocity_limit_per_min = Column(Integer, default=60, nullable=False)
    hold_delay_seconds = Column(Integer, default=60, nullable=False)
    blocked_actions = Column(JSON, default=list, nullable=False)
    restricted_fields = Column(JSON, default=list, nullable=False)
    rules = Column(JSON, default=list, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)


class ActionRegistry(Base):
    __tablename__ = "action_registry"

    action_name = Column(String(128), primary_key=True)
    workspace_id = Column(String(64), ForeignKey("workspaces.id"), nullable=False, index=True)
    action_class = Column(String(32), nullable=False)
    compensating_action = Column(String(128), nullable=True)
    description = Column(Text, default="", nullable=False)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)


class ExecutionTrace(Base):
    __tablename__ = "execution_traces"
    __table_args__ = (
        UniqueConstraint("workspace_id", "agent_id", "idempotency_key", name="uq_trace_idempotency"),
    )

    trace_id = Column(String(64), primary_key=True)
    workspace_id = Column(String(64), ForeignKey("workspaces.id"), nullable=False, index=True)
    agent_id = Column(String(64), ForeignKey("agents.agent_id"), nullable=False, index=True)
    chain_id = Column(String(64), nullable=True, index=True)
    step_index = Column(Integer, nullable=True)
    idempotency_key = Column(String(128), nullable=True)
    action_name = Column(String(128), nullable=False, index=True)
    action_class = Column(String(32), nullable=False)
    payload_json = Column(JSON, default=dict, nullable=False)
    context_text = Column(Text, nullable=True)
    risk_score = Column(Integer, nullable=False)
    decision = Column(String(16), nullable=False, index=True)
    explanation_json = Column(JSON, default=dict, nullable=False)
    execution_status = Column(String(32), default="PENDING", nullable=False)
    rollback_status = Column(String(32), default="NONE", nullable=False)
    approval_id = Column(String(64), nullable=True, index=True)
    hold_id = Column(String(64), nullable=True, index=True)
    is_eval = Column(Boolean, default=False, nullable=False, index=True)
    latency_ms = Column(Float, nullable=False, default=0.0)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False, index=True)
    completed_at = Column(DateTime(timezone=True), nullable=True)
    rollback_confirmed_at = Column(DateTime(timezone=True), nullable=True)


class StateSnapshot(Base):
    __tablename__ = "state_snapshots"

    id = Column(String(64), primary_key=True)
    trace_id = Column(String(64), ForeignKey("execution_traces.trace_id"), unique=True, nullable=False)
    before_state_json = Column(JSON, nullable=True)
    after_state_json = Column(JSON, nullable=True)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)


class ApprovalRequest(Base):
    __tablename__ = "approval_requests"

    approval_id = Column(String(64), primary_key=True)
    trace_id = Column(String(64), ForeignKey("execution_traces.trace_id"), unique=True, nullable=False)
    agent_id = Column(String(64), ForeignKey("agents.agent_id"), nullable=False, index=True)
    status = Column(String(32), default="PENDING", nullable=False, index=True)
    reviewer_note = Column(Text, nullable=True)
    decided_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)


class HoldQueue(Base):
    __tablename__ = "hold_queue"

    hold_id = Column(String(64), primary_key=True)
    trace_id = Column(String(64), ForeignKey("execution_traces.trace_id"), unique=True, nullable=False)
    approval_id = Column(String(64), ForeignKey("approval_requests.approval_id"), nullable=False)
    agent_id = Column(String(64), ForeignKey("agents.agent_id"), nullable=False, index=True)
    action_name = Column(String(128), nullable=False)
    status = Column(String(32), default="HELD", nullable=False, index=True)
    expires_at = Column(DateTime(timezone=True), nullable=False)
    cancelled_at = Column(DateTime(timezone=True), nullable=True)
    released_at = Column(DateTime(timezone=True), nullable=True)
    executed_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)


class AuditLog(Base):
    __tablename__ = "audit_log"

    id = Column(String(64), primary_key=True)
    workspace_id = Column(String(64), ForeignKey("workspaces.id"), nullable=False, index=True)
    trace_id = Column(String(64), nullable=True, index=True)
    chain_id = Column(String(64), nullable=True, index=True)
    actor = Column(String(128), nullable=False)
    event_type = Column(String(64), nullable=False)
    result = Column(String(64), nullable=False)
    details_json = Column(JSON, default=dict, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)


class EvalRun(Base):
    __tablename__ = "eval_runs"

    id = Column(String(64), primary_key=True)
    run_type = Column(String(64), nullable=False)
    dataset_name = Column(String(128), nullable=False)
    source = Column(String(256), nullable=False)
    data_origin = Column(String(32), nullable=False)
    sample_count = Column(Integer, nullable=False)
    possible_leakage = Column(Boolean, default=False, nullable=False)
    metrics_json = Column(JSON, default=dict, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)
