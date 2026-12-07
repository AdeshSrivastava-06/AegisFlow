from datetime import datetime, timedelta
import uuid
from typing import Optional
from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from backend.app.database import ensure_utc, utc_now
from backend.app.models import ApiKey, ApprovalRequest, AuditLog, ExecutionTrace, HoldQueue
from backend.app.routers.policies import get_merged_policy
from backend.app.schemas import ApprovalDecideRequest, ApprovalResponse
from backend.app.services.holds import compute_hold_state


def _to_approval_response(
    approval: ApprovalRequest,
    trace: ExecutionTrace,
    hold: Optional[HoldQueue] = None,
    now: Optional[datetime] = None,
) -> ApprovalResponse:
    hold_status: Optional[str] = None
    seconds_remaining: Optional[int] = None
    if hold is not None:
        hold_status, _released_at, seconds_remaining = compute_hold_state(hold, now=now)
    return ApprovalResponse(
        approval_id=approval.approval_id,
        trace_id=approval.trace_id,
        agent_id=approval.agent_id,
        action_name=trace.action_name,
        action_class=trace.action_class,
        status=approval.status,
        reviewer_note=approval.reviewer_note,
        hold_id=trace.hold_id,
        hold_status=hold_status,
        seconds_remaining=seconds_remaining,
        execution_status=trace.execution_status,
        decided_at=ensure_utc(approval.decided_at),
        created_at=ensure_utc(approval.created_at),
    )


def list_approvals_service(
    db: Session,
    api_key: ApiKey,
    agent_id: Optional[str] = None,
    approval_status: Optional[str] = None,
) -> list[ApprovalResponse]:
    if api_key.role == "agent":
        if agent_id is not None and agent_id != api_key.bound_agent_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Approvals not found",
            )
        agent_id = api_key.bound_agent_id

    query = (
        db.query(ApprovalRequest, ExecutionTrace)
        .join(ExecutionTrace, ApprovalRequest.trace_id == ExecutionTrace.trace_id)
        .filter(ExecutionTrace.workspace_id == api_key.workspace_id)
    )
    if agent_id is not None:
        query = query.filter(ApprovalRequest.agent_id == agent_id)
    if approval_status is not None:
        query = query.filter(ApprovalRequest.status == approval_status.upper())

    rows = query.order_by(ApprovalRequest.created_at.desc()).all()
    now = utc_now()
    hold_ids = [t.hold_id for _a, t in rows if t.hold_id]
    hold_by_id: dict[str, HoldQueue] = {}
    if hold_ids:
        holds = db.query(HoldQueue).filter(HoldQueue.hold_id.in_(hold_ids)).all()
        hold_by_id = {h.hold_id: h for h in holds}
    return [
        _to_approval_response(approval, trace, hold_by_id.get(trace.hold_id) if trace.hold_id else None, now=now)
        for approval, trace in rows
    ]


def get_approval_service(
    db: Session,
    api_key: ApiKey,
    approval_id: str,
) -> ApprovalResponse:
    row = (
        db.query(ApprovalRequest, ExecutionTrace)
        .join(ExecutionTrace, ApprovalRequest.trace_id == ExecutionTrace.trace_id)
        .filter(
            ApprovalRequest.approval_id == approval_id,
            ExecutionTrace.workspace_id == api_key.workspace_id,
        )
        .first()
    )
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Approval '{approval_id}' not found",
        )
    approval, trace = row
    if api_key.role == "agent" and approval.agent_id != api_key.bound_agent_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Approval '{approval_id}' not found",
        )
    now = utc_now()
    hold = (
        db.query(HoldQueue).filter(HoldQueue.hold_id == trace.hold_id).first()
        if trace.hold_id
        else None
    )
    return _to_approval_response(approval, trace, hold, now=now)


def decide_approval_service(
    db: Session,
    admin_key: ApiKey,
    approval_id: str,
    body: ApprovalDecideRequest,
) -> ApprovalResponse:
    target_status = "APPROVED" if body.decision == "APPROVE" else "REJECTED"
    now = utc_now()

    # Verify approval belongs to workspace first
    existing_row = (
        db.query(ApprovalRequest, ExecutionTrace)
        .join(ExecutionTrace, ApprovalRequest.trace_id == ExecutionTrace.trace_id)
        .filter(
            ApprovalRequest.approval_id == approval_id,
            ExecutionTrace.workspace_id == admin_key.workspace_id,
        )
        .first()
    )
    if existing_row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Approval '{approval_id}' not found",
        )

    # Atomic conditional update: only PENDING can transition
    updated = (
        db.query(ApprovalRequest)
        .filter(
            ApprovalRequest.approval_id == approval_id,
            ApprovalRequest.status == "PENDING",
        )
        .update(
            {
                ApprovalRequest.status: target_status,
                ApprovalRequest.reviewer_note: body.reviewer_note,
                ApprovalRequest.decided_at: now,
            },
            synchronize_session=False,
        )
    )
    db.flush()
    db.expire_all()

    approval, trace = (
        db.query(ApprovalRequest, ExecutionTrace)
        .join(ExecutionTrace, ApprovalRequest.trace_id == ExecutionTrace.trace_id)
        .filter(ApprovalRequest.approval_id == approval_id)
        .one()
    )

    if updated == 0:
        if approval.status == target_status:
            existing_hold = (
                db.query(HoldQueue).filter(HoldQueue.hold_id == trace.hold_id).first()
                if trace.hold_id
                else None
            )
            return _to_approval_response(approval, trace, existing_hold, now=utc_now())
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Approval '{approval_id}' is already {approval.status}",
        )

    hold_id: Optional[str] = None
    created_hold: Optional[HoldQueue] = None
    if target_status == "REJECTED":
        trace.execution_status = "CANCELLED"
    elif trace.action_class == "IRREVERSIBLE":
        _, effective_policy, _ = get_merged_policy(db, trace.workspace_id, trace.agent_id)
        hold_id = f"hold_{uuid.uuid4().hex[:14]}"
        expires_at = now + timedelta(seconds=effective_policy.hold_delay_seconds)
        created_hold = HoldQueue(
            hold_id=hold_id,
            trace_id=trace.trace_id,
            approval_id=approval.approval_id,
            agent_id=trace.agent_id,
            action_name=trace.action_name,
            status="HELD",
            expires_at=expires_at,
            created_at=now,
        )
        db.add(created_hold)
        db.flush()
        trace.hold_id = hold_id
        trace.execution_status = "HELD"
    else:
        trace.execution_status = "APPROVED"

    db.add(
        AuditLog(
            id=f"aud_{uuid.uuid4().hex[:14]}",
            workspace_id=admin_key.workspace_id,
            trace_id=trace.trace_id,
            chain_id=trace.chain_id,
            actor=f"{admin_key.name} ({admin_key.id})",
            event_type="APPROVAL_DECIDED",
            result=target_status,
            details_json={
                "approval_id": approval.approval_id,
                "decision": body.decision,
                "reviewer_note": body.reviewer_note,
                "hold_id": hold_id,
            },
            created_at=now,
        )
    )
    db.commit()
    db.refresh(approval)
    db.refresh(trace)
    if created_hold is not None:
        db.refresh(created_hold)
    return _to_approval_response(approval, trace, created_hold, now=now)
