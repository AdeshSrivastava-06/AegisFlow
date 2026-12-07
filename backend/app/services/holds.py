from datetime import datetime
import math
import uuid
from typing import Optional
from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from backend.app.database import ensure_utc, utc_now
from backend.app.models import ApiKey, AuditLog, ExecutionTrace, HoldQueue
from backend.app.schemas import HoldResponse


def compute_hold_state(
    hold: HoldQueue, now: Optional[datetime] = None
) -> tuple[str, Optional[datetime], int]:
    """Compute effective hold status, released_at, and seconds_remaining without writing to DB."""
    current = ensure_utc(now) if now is not None else utc_now()
    expires_at = ensure_utc(hold.expires_at)
    released_at = ensure_utc(hold.released_at)
    if hold.status == "HELD":
        remaining = (expires_at - current).total_seconds()
        if remaining <= 0:
            return "READY_TO_EXECUTE", released_at or expires_at, 0
        return "HELD", released_at, int(math.ceil(remaining))
    return hold.status, released_at, 0


def _to_hold_response(hold: HoldQueue, now: Optional[datetime] = None) -> HoldResponse:
    eff_status, eff_released_at, seconds_remaining = compute_hold_state(hold, now=now)
    return HoldResponse(
        hold_id=hold.hold_id,
        trace_id=hold.trace_id,
        approval_id=hold.approval_id,
        agent_id=hold.agent_id,
        action_name=hold.action_name,
        status=eff_status,
        seconds_remaining=seconds_remaining,
        expires_at=ensure_utc(hold.expires_at),
        cancelled_at=ensure_utc(hold.cancelled_at),
        released_at=eff_released_at,
        executed_at=ensure_utc(hold.executed_at),
        created_at=ensure_utc(hold.created_at),
    )


def expire_held_items(db: Session) -> int:
    now = utc_now()
    count = (
        db.query(HoldQueue)
        .filter(
            HoldQueue.status == "HELD",
            HoldQueue.expires_at <= now,
        )
        .update(
            {
                HoldQueue.status: "READY_TO_EXECUTE",
                HoldQueue.released_at: now,
            },
            synchronize_session=False,
        )
    )
    db.commit()
    return count


def list_holds_service(
    db: Session,
    api_key: ApiKey,
    agent_id: Optional[str] = None,
    hold_status: Optional[str] = None,
) -> list[HoldResponse]:
    now = utc_now()

    if api_key.role == "agent":
        if agent_id is not None and agent_id != api_key.bound_agent_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Holds not found",
            )
        agent_id = api_key.bound_agent_id

    query = (
        db.query(HoldQueue)
        .join(ExecutionTrace, HoldQueue.trace_id == ExecutionTrace.trace_id)
        .filter(ExecutionTrace.workspace_id == api_key.workspace_id)
    )
    if agent_id is not None:
        query = query.filter(HoldQueue.agent_id == agent_id)

    holds = query.order_by(HoldQueue.created_at.desc()).all()
    items = [_to_hold_response(h, now=now) for h in holds]
    if hold_status is not None:
        target = hold_status.upper()
        items = [item for item in items if item.status == target]
    return items


def get_hold_service(
    db: Session,
    api_key: ApiKey,
    hold_id: str,
) -> HoldResponse:
    now = utc_now()

    row = (
        db.query(HoldQueue, ExecutionTrace)
        .join(ExecutionTrace, HoldQueue.trace_id == ExecutionTrace.trace_id)
        .filter(
            HoldQueue.hold_id == hold_id,
            ExecutionTrace.workspace_id == api_key.workspace_id,
        )
        .first()
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Hold '{hold_id}' not found",
        )
    hold, _trace = row
    if api_key.role == "agent" and hold.agent_id != api_key.bound_agent_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Hold '{hold_id}' not found",
        )
    return _to_hold_response(hold, now=now)


def cancel_hold_service(
    db: Session,
    admin_key: ApiKey,
    hold_id: str,
) -> HoldResponse:
    expire_held_items(db)
    now = utc_now()

    row = (
        db.query(HoldQueue, ExecutionTrace)
        .join(ExecutionTrace, HoldQueue.trace_id == ExecutionTrace.trace_id)
        .filter(
            HoldQueue.hold_id == hold_id,
            ExecutionTrace.workspace_id == admin_key.workspace_id,
        )
        .first()
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Hold '{hold_id}' not found",
        )

    updated = (
        db.query(HoldQueue)
        .filter(HoldQueue.hold_id == hold_id, HoldQueue.status == "HELD")
        .update(
            {
                HoldQueue.status: "HELD_AND_CANCELLED",
                HoldQueue.cancelled_at: now,
            },
            synchronize_session=False,
        )
    )
    db.flush()
    db.expire_all()

    hold, trace = (
        db.query(HoldQueue, ExecutionTrace)
        .join(ExecutionTrace, HoldQueue.trace_id == ExecutionTrace.trace_id)
        .filter(HoldQueue.hold_id == hold_id)
        .one()
    )

    if updated == 0:
        if hold.status == "HELD_AND_CANCELLED":
            return _to_hold_response(hold)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Hold '{hold_id}' is already {hold.status} and cannot be cancelled",
        )

    trace.execution_status = "CANCELLED"
    trace.rollback_status = "HELD_AND_CANCELLED"
    db.add(
        AuditLog(
            id=f"aud_{uuid.uuid4().hex[:14]}",
            workspace_id=admin_key.workspace_id,
            trace_id=trace.trace_id,
            chain_id=trace.chain_id,
            actor=f"{admin_key.name} ({admin_key.id})",
            event_type="HOLD_CANCELLED",
            result="HELD_AND_CANCELLED",
            details_json={"hold_id": hold.hold_id},
            created_at=now,
        )
    )
    db.commit()
    db.refresh(hold)
    return _to_hold_response(hold)


def release_hold_service(
    db: Session,
    admin_key: ApiKey,
    hold_id: str,
) -> HoldResponse:
    expire_held_items(db)
    now = utc_now()

    row = (
        db.query(HoldQueue, ExecutionTrace)
        .join(ExecutionTrace, HoldQueue.trace_id == ExecutionTrace.trace_id)
        .filter(
            HoldQueue.hold_id == hold_id,
            ExecutionTrace.workspace_id == admin_key.workspace_id,
        )
        .first()
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Hold '{hold_id}' not found",
        )

    updated = (
        db.query(HoldQueue)
        .filter(HoldQueue.hold_id == hold_id, HoldQueue.status == "HELD")
        .update(
            {
                HoldQueue.status: "READY_TO_EXECUTE",
                HoldQueue.released_at: now,
            },
            synchronize_session=False,
        )
    )
    db.flush()
    db.expire_all()

    hold, trace = (
        db.query(HoldQueue, ExecutionTrace)
        .join(ExecutionTrace, HoldQueue.trace_id == ExecutionTrace.trace_id)
        .filter(HoldQueue.hold_id == hold_id)
        .one()
    )

    if updated == 0:
        if hold.status == "READY_TO_EXECUTE":
            return _to_hold_response(hold)
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Hold '{hold_id}' is {hold.status} and cannot be released",
        )

    db.add(
        AuditLog(
            id=f"aud_{uuid.uuid4().hex[:14]}",
            workspace_id=admin_key.workspace_id,
            trace_id=trace.trace_id,
            chain_id=trace.chain_id,
            actor=f"{admin_key.name} ({admin_key.id})",
            event_type="HOLD_RELEASED",
            result="READY_TO_EXECUTE",
            details_json={"hold_id": hold.hold_id},
            created_at=now,
        )
    )
    db.commit()
    db.refresh(hold)
    return _to_hold_response(hold)
