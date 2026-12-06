import time
import uuid
from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from backend.app.config import settings
from backend.app.database import utc_now
from backend.app.models import (
    ActionRegistry,
    Agent,
    ApprovalRequest,
    ExecutionTrace,
    StateSnapshot,
)
from backend.app.risk_engine import EvaluationContext, run_risk_engine
from backend.app.routers.policies import get_merged_policy
from backend.app.schemas import EvaluateRequest, EvaluateResponse


def _trace_to_evaluate_response(trace: ExecutionTrace) -> EvaluateResponse:
    explanation = trace.explanation_json or {}
    return EvaluateResponse(
        trace_id=trace.trace_id,
        decision=trace.decision,
        risk_score=trace.risk_score,
        action_class=trace.action_class,
        decided_by=explanation.get("decided_by", "unknown"),
        triggered_rules=explanation.get("triggered_rules", []),
        signals=explanation.get("signals", []),
        summary=explanation.get("summary", ""),
        latency_ms=trace.latency_ms,
        approval_id=trace.approval_id,
        is_eval=trace.is_eval,
    )


def evaluate_action(
    db: Session,
    workspace_id: str,
    body: EvaluateRequest,
    signals: list | None = None,
) -> EvaluateResponse:
    started = time.perf_counter()

    # Verify agent exists in workspace
    agent = (
        db.query(Agent)
        .filter(Agent.agent_id == body.agent_id, Agent.workspace_id == workspace_id)
        .first()
    )
    if agent is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Agent '{body.agent_id}' not found",
        )

    # Idempotency check
    if body.idempotency_key:
        existing = (
            db.query(ExecutionTrace)
            .filter(
                ExecutionTrace.workspace_id == workspace_id,
                ExecutionTrace.agent_id == body.agent_id,
                ExecutionTrace.idempotency_key == body.idempotency_key,
            )
            .first()
        )
        if existing is not None:
            if (
                existing.action_name != body.action_name
                or existing.payload_json != body.payload
                or existing.context_text != body.context_text
            ):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="idempotency_key already used with a different payload",
                )
            return _trace_to_evaluate_response(existing)

    # Eval flags are honored only when AEGIS_ALLOW_EVAL_FLAGS=true.
    eval_flags_enabled = settings.AEGIS_ALLOW_EVAL_FLAGS
    skip_velocity = eval_flags_enabled and (body.eval_mode or body.eval_skip_velocity)
    force_reversible = eval_flags_enabled and (body.eval_mode or body.eval_force_reversible)
    is_eval = eval_flags_enabled and (
        body.eval_mode or body.eval_skip_velocity or body.eval_force_reversible
    )

    # Action class lookup (unknown defaults to IRREVERSIBLE; force_reversible overrides only in injection evals)
    if force_reversible:
        action_class = "REVERSIBLE"
    else:
        registry_entry = (
            db.query(ActionRegistry)
            .filter(
                ActionRegistry.workspace_id == workspace_id,
                ActionRegistry.action_name == body.action_name,
            )
            .first()
        )
        action_class = registry_entry.action_class if registry_entry else "IRREVERSIBLE"

    _, effective_policy, _ = get_merged_policy(db, workspace_id, body.agent_id)
    ctx = EvaluationContext(
        workspace_id=workspace_id,
        agent_id=body.agent_id,
        action_name=body.action_name,
        action_class=action_class,
        payload=body.payload,
        context_text=body.context_text,
        policy=effective_policy,
        eval_mode=skip_velocity,
        db=db,
    )
    engine_result = run_risk_engine(ctx, signals=signals)
    decision = engine_result["decision"]

    trace_id = f"tr_{uuid.uuid4().hex[:16]}"
    approval_id = f"apr_{uuid.uuid4().hex[:14]}" if decision == "PAUSE" else None
    now = utc_now()
    latency_ms = round((time.perf_counter() - started) * 1000.0, 3)

    explanation_json = {
        "decided_by": engine_result["decided_by"],
        "triggered_rules": engine_result["triggered_rules"],
        "signals": engine_result["signals"],
        "summary": engine_result["summary"],
    }

    trace = ExecutionTrace(
        trace_id=trace_id,
        workspace_id=workspace_id,
        agent_id=body.agent_id,
        chain_id=body.chain_id,
        step_index=body.step_index,
        idempotency_key=body.idempotency_key,
        action_name=body.action_name,
        action_class=action_class,
        payload_json=body.payload,
        context_text=body.context_text,
        risk_score=engine_result["risk_score"],
        decision=decision,
        explanation_json=explanation_json,
        execution_status="BLOCKED" if decision == "BLOCK" else "PENDING",
        rollback_status="NONE",
        approval_id=None,
        hold_id=None,
        is_eval=is_eval,
        latency_ms=latency_ms,
        created_at=now,
    )
    db.add(trace)
    db.flush()

    # BLOCK creates no snapshot and no approval request
    if decision != "BLOCK":
        if body.before_state is not None:
            db.add(
                StateSnapshot(
                    id=f"snap_{uuid.uuid4().hex[:14]}",
                    trace_id=trace_id,
                    before_state_json=body.before_state,
                    after_state_json=None,
                    created_at=now,
                    updated_at=now,
                )
            )
            db.flush()
        if decision == "PAUSE":
            db.add(
                ApprovalRequest(
                    approval_id=approval_id,
                    trace_id=trace_id,
                    agent_id=body.agent_id,
                    status="PENDING",
                    created_at=now,
                )
            )
            db.flush()
            trace.approval_id = approval_id

    db.commit()
    db.refresh(trace)
    return _trace_to_evaluate_response(trace)
