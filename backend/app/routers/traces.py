from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from backend.app.auth import enforce_agent_binding, get_current_api_key
from backend.app.database import ensure_utc, get_db
from backend.app.models import ApiKey, ExecutionTrace, StateSnapshot
from backend.app.schemas import TraceResponse

router = APIRouter(prefix="/v1/traces", tags=["traces"])


def _to_trace_response(trace: ExecutionTrace, snapshot: Optional[StateSnapshot]) -> TraceResponse:
    explanation = trace.explanation_json or {}
    return TraceResponse(
        trace_id=trace.trace_id,
        workspace_id=trace.workspace_id,
        agent_id=trace.agent_id,
        chain_id=trace.chain_id,
        step_index=trace.step_index,
        idempotency_key=trace.idempotency_key,
        action_name=trace.action_name,
        action_class=trace.action_class,
        payload=trace.payload_json or {},
        context_text=trace.context_text,
        risk_score=trace.risk_score,
        decision=trace.decision,
        decided_by=explanation.get("decided_by", "unknown"),
        triggered_rules=explanation.get("triggered_rules", []),
        signals=explanation.get("signals", []),
        summary=explanation.get("summary", ""),
        execution_status=trace.execution_status,
        rollback_status=trace.rollback_status,
        approval_id=trace.approval_id,
        hold_id=trace.hold_id,
        is_eval=trace.is_eval,
        latency_ms=trace.latency_ms,
        before_state=snapshot.before_state_json if snapshot else None,
        after_state=snapshot.after_state_json if snapshot else None,
        created_at=ensure_utc(trace.created_at),
        completed_at=ensure_utc(trace.completed_at),
        rollback_confirmed_at=ensure_utc(trace.rollback_confirmed_at),
    )


@router.get("", response_model=list[TraceResponse])
def list_traces(
    agent_id: Optional[str] = Query(default=None),
    decision: Optional[str] = Query(default=None),
    chain_id: Optional[str] = Query(default=None),
    include_eval: bool = Query(default=False),
    limit: int = Query(default=100, ge=1, le=500),
    api_key: ApiKey = Depends(get_current_api_key),
    db: Session = Depends(get_db),
):
    enforce_agent_binding(api_key, agent_id)
    effective_agent_id = api_key.bound_agent_id if api_key.role == "agent" else agent_id

    query = db.query(ExecutionTrace).filter(ExecutionTrace.workspace_id == api_key.workspace_id)
    if effective_agent_id is not None:
        query = query.filter(ExecutionTrace.agent_id == effective_agent_id)
    if decision is not None:
        query = query.filter(ExecutionTrace.decision == decision.upper())
    if chain_id is not None:
        query = query.filter(ExecutionTrace.chain_id == chain_id)
    if not include_eval:
        query = query.filter(ExecutionTrace.is_eval.is_(False))

    traces = query.order_by(ExecutionTrace.created_at.desc()).limit(limit).all()
    if not traces:
        return []

    trace_ids = [t.trace_id for t in traces]
    snapshots = (
        db.query(StateSnapshot).filter(StateSnapshot.trace_id.in_(trace_ids)).all()
    )
    snap_by_trace = {s.trace_id: s for s in snapshots}
    return [_to_trace_response(t, snap_by_trace.get(t.trace_id)) for t in traces]


@router.get("/{trace_id}", response_model=TraceResponse)
def get_trace(
    trace_id: str,
    api_key: ApiKey = Depends(get_current_api_key),
    db: Session = Depends(get_db),
):
    trace = (
        db.query(ExecutionTrace)
        .filter(
            ExecutionTrace.trace_id == trace_id,
            ExecutionTrace.workspace_id == api_key.workspace_id,
        )
        .first()
    )
    if trace is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Trace '{trace_id}' not found",
        )
    enforce_agent_binding(api_key, trace.agent_id)

    snapshot = db.query(StateSnapshot).filter(StateSnapshot.trace_id == trace_id).first()
    return _to_trace_response(trace, snapshot)
