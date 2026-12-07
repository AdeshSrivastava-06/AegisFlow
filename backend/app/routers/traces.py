import base64
from datetime import datetime
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import and_, or_
from sqlalchemy.orm import Session

from backend.app.auth import enforce_agent_binding, get_current_api_key
from backend.app.database import ensure_utc, get_db, utc_now
from backend.app.models import ApiKey, ExecutionTrace, HoldQueue, StateSnapshot
from backend.app.schemas import TraceResponse
from backend.app.services.holds import compute_hold_state

router = APIRouter(prefix="/v1/traces", tags=["traces"])


def _to_trace_response(
    trace: ExecutionTrace,
    snapshot: Optional[StateSnapshot],
    hold: Optional[HoldQueue] = None,
    now: Optional[datetime] = None,
) -> TraceResponse:
    explanation = trace.explanation_json or {}
    hold_status: Optional[str] = None
    seconds_remaining: Optional[int] = None
    if hold is not None:
        hold_status, _released_at, seconds_remaining = compute_hold_state(hold, now=now)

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
        hold_status=hold_status,
        seconds_remaining=seconds_remaining,
        is_eval=trace.is_eval,
        latency_ms=trace.latency_ms,
        before_state=snapshot.before_state_json if snapshot else None,
        after_state=snapshot.after_state_json if snapshot else None,
        created_at=ensure_utc(trace.created_at),
        completed_at=ensure_utc(trace.completed_at),
        rollback_confirmed_at=ensure_utc(trace.rollback_confirmed_at),
    )


def _encode_cursor(created_at: datetime, trace_id: str) -> str:
    payload = f"{ensure_utc(created_at).isoformat()}|{trace_id}".encode("utf-8")
    return base64.urlsafe_b64encode(payload).rstrip(b"=").decode("ascii")


def _parse_cursor(raw_cursor: str) -> tuple[datetime, str]:
    token = raw_cursor.strip()
    if not token:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid cursor",
        )
    padded = token + ("=" * (-len(token) % 4))
    try:
        decoded = base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8")
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid cursor",
        ) from exc

    parts = decoded.split("|", 1)
    if len(parts) != 2 or not parts[0] or not parts[1]:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid cursor",
        )
    try:
        dt = ensure_utc(datetime.fromisoformat(parts[0]))
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid cursor",
        ) from exc
    return dt, parts[1]


@router.get("", response_model=list[TraceResponse])
def list_traces(
    response: Response,
    agent_id: Optional[str] = Query(default=None),
    decision: Optional[str] = Query(default=None),
    exec_status: Optional[str] = Query(default=None, alias="status"),
    chain_id: Optional[str] = Query(default=None),
    include_eval: bool = Query(default=False),
    limit: int = Query(default=100, ge=1, le=500),
    cursor: Optional[str] = Query(default=None),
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
    if exec_status is not None:
        query = query.filter(ExecutionTrace.execution_status == exec_status.upper())
    if chain_id is not None:
        query = query.filter(ExecutionTrace.chain_id == chain_id)
    if not include_eval:
        query = query.filter(ExecutionTrace.is_eval.is_(False))
    if cursor is not None:
        cursor_dt, cursor_id = _parse_cursor(cursor)
        query = query.filter(
            or_(
                ExecutionTrace.created_at < cursor_dt,
                and_(
                    ExecutionTrace.created_at == cursor_dt,
                    ExecutionTrace.trace_id < cursor_id,
                ),
            )
        )

    rows = (
        query.order_by(ExecutionTrace.created_at.desc(), ExecutionTrace.trace_id.desc())
        .limit(limit + 1)
        .all()
    )
    if len(rows) > limit:
        traces = rows[:limit]
        last = traces[-1]
        response.headers["X-Next-Cursor"] = _encode_cursor(last.created_at, last.trace_id)
    else:
        traces = rows

    if not traces:
        return []

    now = utc_now()
    trace_ids = [t.trace_id for t in traces]
    snapshots = (
        db.query(StateSnapshot).filter(StateSnapshot.trace_id.in_(trace_ids)).all()
    )
    snap_by_trace = {s.trace_id: s for s in snapshots}

    hold_ids = [t.hold_id for t in traces if t.hold_id]
    hold_by_id: dict[str, HoldQueue] = {}
    if hold_ids:
        holds = db.query(HoldQueue).filter(HoldQueue.hold_id.in_(hold_ids)).all()
        hold_by_id = {h.hold_id: h for h in holds}

    return [
        _to_trace_response(
            t,
            snap_by_trace.get(t.trace_id),
            hold_by_id.get(t.hold_id) if t.hold_id else None,
            now=now,
        )
        for t in traces
    ]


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

    now = utc_now()
    snapshot = db.query(StateSnapshot).filter(StateSnapshot.trace_id == trace_id).first()
    hold = (
        db.query(HoldQueue).filter(HoldQueue.hold_id == trace.hold_id).first()
        if trace.hold_id
        else None
    )
    return _to_trace_response(trace, snapshot, hold, now=now)
