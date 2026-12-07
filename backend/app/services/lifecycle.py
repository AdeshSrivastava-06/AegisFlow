from datetime import datetime, timedelta
import math
import uuid
from typing import Optional
from fastapi import HTTPException, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from backend.app.auth import enforce_agent_binding
from backend.app.database import ensure_utc, utc_now
from backend.app.models import (
    ActionRegistry,
    ApiKey,
    ApprovalRequest,
    AuditLog,
    ExecutionTrace,
    HoldQueue,
    StateSnapshot,
)
from backend.app.schemas import (
    ChainResponse,
    ChainRollbackResponse,
    ChainStepResponse,
    ChainSummaryResponse,
    CompleteRequest,
    CompleteResponse,
    LatencyStats,
    RollbackConfirmResponse,
    RollbackResponse,
    StatsBucket,
    StatsResponse,
)
from backend.app.services.holds import expire_held_items


def _actor_label(api_key: ApiKey) -> str:
    return f"{api_key.name} ({api_key.id})"


def _get_trace_for_caller(db: Session, api_key: ApiKey, trace_id: str) -> ExecutionTrace:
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
    if api_key.role == "agent" and trace.agent_id != api_key.bound_agent_id:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Trace '{trace_id}' not found",
        )
    return trace


def complete_action_service(
    db: Session,
    api_key: ApiKey,
    trace_id: str,
    body: CompleteRequest,
) -> CompleteResponse:
    trace = _get_trace_for_caller(db, api_key, trace_id)
    if trace.hold_id is not None:
        expire_held_items(db)
        db.expire_all()
        trace = _get_trace_for_caller(db, api_key, trace_id)

    snapshot = db.query(StateSnapshot).filter(StateSnapshot.trace_id == trace_id).first()

    # Idempotent / conflict check if already completed
    if trace.execution_status in ("SUCCESS", "FAILED"):
        if trace.execution_status == body.status:
            hold_status = None
            if trace.hold_id:
                hold = db.query(HoldQueue).filter(HoldQueue.hold_id == trace.hold_id).first()
                hold_status = hold.status if hold else None
            return CompleteResponse(
                trace_id=trace.trace_id,
                execution_status=trace.execution_status,
                rollback_status=trace.rollback_status,
                hold_status=hold_status,
                after_state=snapshot.after_state_json if snapshot else None,
                completed_at=ensure_utc(trace.completed_at),
            )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Trace '{trace_id}' already completed with status {trace.execution_status}",
        )

    # Check eligibility from decision + approval status + hold status
    approval = (
        db.query(ApprovalRequest)
        .filter(ApprovalRequest.approval_id == trace.approval_id)
        .first()
        if trace.approval_id
        else None
    )
    hold = (
        db.query(HoldQueue).filter(HoldQueue.hold_id == trace.hold_id).first()
        if trace.hold_id
        else None
    )

    if trace.decision == "BLOCK":
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Blocked action cannot be completed",
        )
    if trace.decision == "PAUSE":
        if approval is None or approval.status != "APPROVED":
            approval_state = approval.status if approval else "MISSING"
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Paused action cannot be completed while approval is {approval_state}",
            )
        if trace.action_class == "IRREVERSIBLE" or trace.hold_id is not None:
            if hold is None or hold.status != "READY_TO_EXECUTE":
                hold_state = hold.status if hold else "MISSING"
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail=f"Irreversible action cannot be completed while hold is {hold_state}",
                )
        elif trace.execution_status != "APPROVED":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Action cannot be completed in status {trace.execution_status}",
            )
    elif trace.decision == "ALLOW":
        if trace.execution_status != "PENDING":
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"Action cannot be completed in status {trace.execution_status}",
            )

    now = utc_now()
    initial_rollback_status = "READY" if body.status == "SUCCESS" else "NONE"
    updated = (
        db.query(ExecutionTrace)
        .filter(
            ExecutionTrace.trace_id == trace_id,
            ExecutionTrace.execution_status.in_(["PENDING", "APPROVED", "HELD"]),
        )
        .update(
            {
                ExecutionTrace.execution_status: body.status,
                ExecutionTrace.rollback_status: initial_rollback_status,
                ExecutionTrace.completed_at: now,
            },
            synchronize_session=False,
        )
    )
    db.flush()

    if updated == 0:
        db.expire_all()
        trace = _get_trace_for_caller(db, api_key, trace_id)
        if trace.execution_status == body.status:
            snapshot = db.query(StateSnapshot).filter(StateSnapshot.trace_id == trace_id).first()
            hold = (
                db.query(HoldQueue).filter(HoldQueue.hold_id == trace.hold_id).first()
                if trace.hold_id
                else None
            )
            return CompleteResponse(
                trace_id=trace.trace_id,
                execution_status=trace.execution_status,
                rollback_status=trace.rollback_status,
                hold_status=hold.status if hold else None,
                after_state=snapshot.after_state_json if snapshot else None,
                completed_at=ensure_utc(trace.completed_at),
            )
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Trace '{trace_id}' cannot be completed in status {trace.execution_status}",
        )

    hold_status: Optional[str] = None
    if trace.hold_id:
        hold_updated = (
            db.query(HoldQueue)
            .filter(
                HoldQueue.hold_id == trace.hold_id,
                HoldQueue.status == "READY_TO_EXECUTE",
            )
            .update(
                {
                    HoldQueue.status: "EXECUTED",
                    HoldQueue.executed_at: now,
                },
                synchronize_session=False,
            )
        )
        if hold_updated == 0:
            db.rollback()
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Hold is not READY_TO_EXECUTE",
            )
        hold_status = "EXECUTED"

    if body.after_state is not None:
        if snapshot is None:
            snapshot = StateSnapshot(
                id=f"snap_{uuid.uuid4().hex[:14]}",
                trace_id=trace.trace_id,
                before_state_json=None,
                after_state_json=body.after_state,
                created_at=now,
                updated_at=now,
            )
            db.add(snapshot)
        else:
            snapshot.after_state_json = body.after_state
            snapshot.updated_at = now
        db.flush()

    db.commit()
    db.expire_all()
    trace = _get_trace_for_caller(db, api_key, trace_id)
    snapshot = db.query(StateSnapshot).filter(StateSnapshot.trace_id == trace_id).first()
    return CompleteResponse(
        trace_id=trace.trace_id,
        execution_status=trace.execution_status,
        rollback_status=trace.rollback_status,
        hold_status=hold_status,
        after_state=snapshot.after_state_json if snapshot else None,
        completed_at=ensure_utc(trace.completed_at),
    )


def _get_compensating_action(db: Session, workspace_id: str, action_name: str) -> Optional[str]:
    entry = (
        db.query(ActionRegistry)
        .filter(
            ActionRegistry.workspace_id == workspace_id,
            ActionRegistry.action_name == action_name,
        )
        .first()
    )
    if entry and entry.compensating_action:
        return entry.compensating_action
    return None


def _build_comp_payload(
    trace: ExecutionTrace,
    before_state: Optional[dict],
    after_state: Optional[dict],
) -> dict:
    return {
        "original_payload": trace.payload_json or {},
        "before_state": before_state,
        "after_state": after_state,
    }


def _already_processed_response(
    db: Session,
    trace: ExecutionTrace,
    before_state: Optional[dict],
    after_state: Optional[dict],
) -> tuple[Optional[RollbackResponse], bool]:
    rs = trace.rollback_status
    confirmed_at = ensure_utc(trace.rollback_confirmed_at)

    if rs == "ROLLED_BACK":
        return (
            RollbackResponse(
                trace_id=trace.trace_id,
                agent_id=trace.agent_id,
                step_index=trace.step_index,
                action_name=trace.action_name,
                action_class=trace.action_class,
                execution_status=trace.execution_status,
                rollback_status=rs,
                outcome="ROLLED_BACK",
                already_processed=True,
                effect_uncertain=False,
                message="Already rolled back (restore data was issued).",
                before_state=before_state,
                after_state=after_state,
                rollback_confirmed_at=confirmed_at,
            ),
            False,
        )

    if rs == "COMPENSATED":
        comp_action = _get_compensating_action(db, trace.workspace_id, trace.action_name)
        return (
            RollbackResponse(
                trace_id=trace.trace_id,
                agent_id=trace.agent_id,
                step_index=trace.step_index,
                action_name=trace.action_name,
                action_class=trace.action_class,
                execution_status=trace.execution_status,
                rollback_status=rs,
                outcome="COMPENSATED",
                already_processed=True,
                effect_uncertain=False,
                message=f"Already compensated with '{comp_action}'.",
                before_state=before_state,
                after_state=after_state,
                compensating_action=comp_action,
                compensating_payload=_build_comp_payload(trace, before_state, after_state),
                rollback_confirmed_at=confirmed_at,
            ),
            False,
        )

    if rs == "HELD_AND_CANCELLED":
        return (
            RollbackResponse(
                trace_id=trace.trace_id,
                agent_id=trace.agent_id,
                step_index=trace.step_index,
                action_name=trace.action_name,
                action_class=trace.action_class,
                execution_status=trace.execution_status,
                rollback_status=rs,
                outcome="HELD_AND_CANCELLED",
                already_processed=True,
                message="Hold was already cancelled before execution.",
            ),
            False,
        )

    if rs == "IRREVERSIBLE_BLOCKED":
        return (
            RollbackResponse(
                trace_id=trace.trace_id,
                agent_id=trace.agent_id,
                step_index=trace.step_index,
                action_name=trace.action_name,
                action_class=trace.action_class,
                execution_status=trace.execution_status,
                rollback_status=rs,
                outcome="IRREVERSIBLE_BLOCKED",
                already_processed=True,
                message="Cannot roll back: irreversible action was already executed.",
                before_state=before_state,
                after_state=after_state,
            ),
            False,
        )

    if trace.execution_status == "FAILED" and rs == "FAILED" and trace.action_class in ("COMPENSATABLE", "IRREVERSIBLE"):
        comp_action = (
            _get_compensating_action(db, trace.workspace_id, trace.action_name)
            if trace.action_class == "COMPENSATABLE"
            else None
        )
        return (
            RollbackResponse(
                trace_id=trace.trace_id,
                agent_id=trace.agent_id,
                step_index=trace.step_index,
                action_name=trace.action_name,
                action_class=trace.action_class,
                execution_status=trace.execution_status,
                rollback_status=rs,
                outcome="FAILED_STEP_HINT",
                already_processed=True,
                effect_uncertain=True,
                message="Step failed; it is unknown whether the effect was applied, so verify before compensating.",
                before_state=before_state,
                after_state=after_state,
                compensating_action=comp_action,
                compensating_payload=_build_comp_payload(trace, before_state, after_state)
                if trace.action_class == "COMPENSATABLE"
                else None,
            ),
            False,
        )

    if rs == "FAILED":
        return (
            RollbackResponse(
                trace_id=trace.trace_id,
                agent_id=trace.agent_id,
                step_index=trace.step_index,
                action_name=trace.action_name,
                action_class=trace.action_class,
                execution_status=trace.execution_status,
                rollback_status=rs,
                outcome="FAILED",
                already_processed=True,
                message=f"No compensating_action registered for COMPENSATABLE action '{trace.action_name}'.",
            ),
            True,
        )

    return None, False


def _rollback_single_trace(
    db: Session,
    api_key: ApiKey,
    trace_id: str,
) -> tuple[RollbackResponse, bool]:
    trace = _get_trace_for_caller(db, api_key, trace_id)
    if trace.hold_id is not None:
        expire_held_items(db)
        db.expire_all()
        trace = _get_trace_for_caller(db, api_key, trace_id)

    snapshot = db.query(StateSnapshot).filter(StateSnapshot.trace_id == trace_id).first()
    before_state = snapshot.before_state_json if snapshot else None
    after_state = snapshot.after_state_json if snapshot else None

    already, is_err = _already_processed_response(db, trace, before_state, after_state)
    if already is not None:
        return already, is_err

    approval = (
        db.query(ApprovalRequest)
        .filter(ApprovalRequest.approval_id == trace.approval_id)
        .first()
        if trace.approval_id
        else None
    )
    hold = (
        db.query(HoldQueue).filter(HoldQueue.hold_id == trace.hold_id).first()
        if trace.hold_id
        else None
    )

    # Cancel still-HELD irreversible hold
    if trace.decision == "PAUSE" and approval and approval.status == "APPROVED" and hold is not None and trace.execution_status == "HELD":
        if hold.status == "HELD":
            now = utc_now()
            hold_updated = (
                db.query(HoldQueue)
                .filter(HoldQueue.hold_id == hold.hold_id, HoldQueue.status == "HELD")
                .update(
                    {
                        HoldQueue.status: "HELD_AND_CANCELLED",
                        HoldQueue.cancelled_at: now,
                    },
                    synchronize_session=False,
                )
            )
            db.flush()
            if hold_updated == 1:
                db.query(ExecutionTrace).filter(ExecutionTrace.trace_id == trace_id).update(
                    {
                        ExecutionTrace.execution_status: "CANCELLED",
                        ExecutionTrace.rollback_status: "HELD_AND_CANCELLED",
                    },
                    synchronize_session=False,
                )
                db.add(
                    AuditLog(
                        id=f"aud_{uuid.uuid4().hex[:14]}",
                        workspace_id=api_key.workspace_id,
                        trace_id=trace.trace_id,
                        chain_id=trace.chain_id,
                        actor=_actor_label(api_key),
                        event_type="ROLLBACK",
                        result="HELD_AND_CANCELLED",
                        details_json={"hold_id": hold.hold_id},
                        created_at=now,
                    )
                )
                db.commit()
                return (
                    RollbackResponse(
                        trace_id=trace.trace_id,
                        agent_id=trace.agent_id,
                        step_index=trace.step_index,
                        action_name=trace.action_name,
                        action_class=trace.action_class,
                        execution_status="CANCELLED",
                        rollback_status="HELD_AND_CANCELLED",
                        outcome="HELD_AND_CANCELLED",
                        message="Cancelled pending hold before execution.",
                    ),
                    False,
                )
            db.expire_all()
            return _rollback_single_trace(db, api_key, trace_id)

        return (
            RollbackResponse(
                trace_id=trace.trace_id,
                agent_id=trace.agent_id,
                step_index=trace.step_index,
                action_name=trace.action_name,
                action_class=trace.action_class,
                execution_status=trace.execution_status,
                rollback_status=trace.rollback_status,
                outcome="SKIPPED",
                message=f"Hold is {hold.status} and action has not executed; cannot roll back.",
            ),
            True,
        )

    # Never-executed traces (decision + approval status)
    if trace.decision == "BLOCK":
        return (
            RollbackResponse(
                trace_id=trace.trace_id,
                agent_id=trace.agent_id,
                step_index=trace.step_index,
                action_name=trace.action_name,
                action_class=trace.action_class,
                execution_status=trace.execution_status,
                rollback_status=trace.rollback_status,
                outcome="SKIPPED",
                message="Skipped: action was blocked and never executed.",
            ),
            True,
        )
    if trace.decision == "PAUSE" and (approval is None or approval.status != "APPROVED"):
        reason = "rejected" if (approval and approval.status == "REJECTED") else "pending approval"
        return (
            RollbackResponse(
                trace_id=trace.trace_id,
                agent_id=trace.agent_id,
                step_index=trace.step_index,
                action_name=trace.action_name,
                action_class=trace.action_class,
                execution_status=trace.execution_status,
                rollback_status=trace.rollback_status,
                outcome="SKIPPED",
                message=f"Skipped: action is {reason} and never executed.",
            ),
            True,
        )
    if trace.execution_status not in ("SUCCESS", "FAILED"):
        return (
            RollbackResponse(
                trace_id=trace.trace_id,
                agent_id=trace.agent_id,
                step_index=trace.step_index,
                action_name=trace.action_name,
                action_class=trace.action_class,
                execution_status=trace.execution_status,
                rollback_status=trace.rollback_status,
                outcome="SKIPPED",
                message=f"Skipped: action status is {trace.execution_status} and has not executed.",
            ),
            True,
        )

    now = utc_now()

    # Completed FAILED step (starts with rollback_status == NONE until rollback is requested)
    if trace.execution_status == "FAILED":
        if trace.action_class == "REVERSIBLE":
            updated = (
                db.query(ExecutionTrace)
                .filter(ExecutionTrace.trace_id == trace_id, ExecutionTrace.rollback_status == "NONE")
                .update({ExecutionTrace.rollback_status: "ROLLED_BACK"}, synchronize_session=False)
            )
            if updated == 0:
                db.expire_all()
                trace = _get_trace_for_caller(db, api_key, trace_id)
                res, err = _already_processed_response(db, trace, before_state, after_state)
                return res, err
            db.add(
                AuditLog(
                    id=f"aud_{uuid.uuid4().hex[:14]}",
                    workspace_id=api_key.workspace_id,
                    trace_id=trace.trace_id,
                    chain_id=trace.chain_id,
                    actor=_actor_label(api_key),
                    event_type="ROLLBACK",
                    result="ROLLED_BACK",
                    details_json={"execution_status": "FAILED"},
                    created_at=now,
                )
            )
            db.commit()
            return (
                RollbackResponse(
                    trace_id=trace.trace_id,
                    agent_id=trace.agent_id,
                    step_index=trace.step_index,
                    action_name=trace.action_name,
                    action_class=trace.action_class,
                    execution_status=trace.execution_status,
                    rollback_status="ROLLED_BACK",
                    outcome="ROLLED_BACK",
                    effect_uncertain=False,
                    before_state=before_state,
                    after_state=after_state,
                    message="Step failed; returned before_state to restore.",
                ),
                False,
            )

        # COMPENSATABLE or IRREVERSIBLE FAILED step -> return hint with effect_uncertain=True
        comp_action = (
            _get_compensating_action(db, trace.workspace_id, trace.action_name)
            if trace.action_class == "COMPENSATABLE"
            else None
        )
        updated = (
            db.query(ExecutionTrace)
            .filter(ExecutionTrace.trace_id == trace_id, ExecutionTrace.rollback_status == "NONE")
            .update({ExecutionTrace.rollback_status: "FAILED"}, synchronize_session=False)
        )
        if updated == 0:
            db.expire_all()
            trace = _get_trace_for_caller(db, api_key, trace_id)
            res, err = _already_processed_response(db, trace, before_state, after_state)
            return res, err
        db.add(
            AuditLog(
                id=f"aud_{uuid.uuid4().hex[:14]}",
                workspace_id=api_key.workspace_id,
                trace_id=trace.trace_id,
                chain_id=trace.chain_id,
                actor=_actor_label(api_key),
                event_type="ROLLBACK",
                result="FAILED_STEP_HINT",
                details_json={"effect_uncertain": True},
                created_at=now,
            )
        )
        db.commit()
        return (
            RollbackResponse(
                trace_id=trace.trace_id,
                agent_id=trace.agent_id,
                step_index=trace.step_index,
                action_name=trace.action_name,
                action_class=trace.action_class,
                execution_status=trace.execution_status,
                rollback_status="FAILED",
                outcome="FAILED_STEP_HINT",
                effect_uncertain=True,
                before_state=before_state,
                after_state=after_state,
                compensating_action=comp_action,
                compensating_payload=_build_comp_payload(trace, before_state, after_state)
                if trace.action_class == "COMPENSATABLE"
                else None,
                message="Step failed; it is unknown whether the effect was applied, so verify before compensating.",
            ),
            False,
        )

    # Completed SUCCESS step
    if trace.action_class == "REVERSIBLE":
        updated = (
            db.query(ExecutionTrace)
            .filter(ExecutionTrace.trace_id == trace_id, ExecutionTrace.rollback_status == "READY")
            .update({ExecutionTrace.rollback_status: "ROLLED_BACK"}, synchronize_session=False)
        )
        if updated == 0:
            db.expire_all()
            trace = _get_trace_for_caller(db, api_key, trace_id)
            res, err = _already_processed_response(db, trace, before_state, after_state)
            return res, err
        db.add(
            AuditLog(
                id=f"aud_{uuid.uuid4().hex[:14]}",
                workspace_id=api_key.workspace_id,
                trace_id=trace.trace_id,
                chain_id=trace.chain_id,
                actor=_actor_label(api_key),
                event_type="ROLLBACK",
                result="ROLLED_BACK",
                details_json={},
                created_at=now,
            )
        )
        db.commit()
        return (
            RollbackResponse(
                trace_id=trace.trace_id,
                agent_id=trace.agent_id,
                step_index=trace.step_index,
                action_name=trace.action_name,
                action_class=trace.action_class,
                execution_status=trace.execution_status,
                rollback_status="ROLLED_BACK",
                outcome="ROLLED_BACK",
                before_state=before_state,
                after_state=after_state,
                message="Restore data issued from before_state snapshot.",
            ),
            False,
        )

    if trace.action_class == "COMPENSATABLE":
        comp_action = _get_compensating_action(db, trace.workspace_id, trace.action_name)
        if not comp_action:
            updated = (
                db.query(ExecutionTrace)
                .filter(ExecutionTrace.trace_id == trace_id, ExecutionTrace.rollback_status == "READY")
                .update({ExecutionTrace.rollback_status: "FAILED"}, synchronize_session=False)
            )
            if updated == 0:
                db.expire_all()
                trace = _get_trace_for_caller(db, api_key, trace_id)
                res, err = _already_processed_response(db, trace, before_state, after_state)
                return res, err
            db.add(
                AuditLog(
                    id=f"aud_{uuid.uuid4().hex[:14]}",
                    workspace_id=api_key.workspace_id,
                    trace_id=trace.trace_id,
                    chain_id=trace.chain_id,
                    actor=_actor_label(api_key),
                    event_type="ROLLBACK",
                    result="FAILED",
                    details_json={"reason": "missing_compensating_action"},
                    created_at=now,
                )
            )
            db.commit()
            return (
                RollbackResponse(
                    trace_id=trace.trace_id,
                    agent_id=trace.agent_id,
                    step_index=trace.step_index,
                    action_name=trace.action_name,
                    action_class=trace.action_class,
                    execution_status=trace.execution_status,
                    rollback_status="FAILED",
                    outcome="FAILED",
                    message=f"No compensating_action registered for COMPENSATABLE action '{trace.action_name}'.",
                ),
                True,
            )

        updated = (
            db.query(ExecutionTrace)
            .filter(ExecutionTrace.trace_id == trace_id, ExecutionTrace.rollback_status == "READY")
            .update({ExecutionTrace.rollback_status: "COMPENSATED"}, synchronize_session=False)
        )
        if updated == 0:
            db.expire_all()
            trace = _get_trace_for_caller(db, api_key, trace_id)
            res, err = _already_processed_response(db, trace, before_state, after_state)
            return res, err
        db.add(
            AuditLog(
                id=f"aud_{uuid.uuid4().hex[:14]}",
                workspace_id=api_key.workspace_id,
                trace_id=trace.trace_id,
                chain_id=trace.chain_id,
                actor=_actor_label(api_key),
                event_type="ROLLBACK",
                result="COMPENSATED",
                details_json={"compensating_action": comp_action},
                created_at=now,
            )
        )
        db.commit()
        return (
            RollbackResponse(
                trace_id=trace.trace_id,
                agent_id=trace.agent_id,
                step_index=trace.step_index,
                action_name=trace.action_name,
                action_class=trace.action_class,
                execution_status=trace.execution_status,
                rollback_status="COMPENSATED",
                outcome="COMPENSATED",
                before_state=before_state,
                after_state=after_state,
                compensating_action=comp_action,
                compensating_payload=_build_comp_payload(trace, before_state, after_state),
                message=f"Compensating action '{comp_action}' issued.",
            ),
            False,
        )

    # IRREVERSIBLE after execution
    updated = (
        db.query(ExecutionTrace)
        .filter(ExecutionTrace.trace_id == trace_id, ExecutionTrace.rollback_status == "READY")
        .update({ExecutionTrace.rollback_status: "IRREVERSIBLE_BLOCKED"}, synchronize_session=False)
    )
    if updated == 0:
        db.expire_all()
        trace = _get_trace_for_caller(db, api_key, trace_id)
        res, err = _already_processed_response(db, trace, before_state, after_state)
        return res, err
    db.add(
        AuditLog(
            id=f"aud_{uuid.uuid4().hex[:14]}",
            workspace_id=api_key.workspace_id,
            trace_id=trace.trace_id,
            chain_id=trace.chain_id,
            actor=_actor_label(api_key),
            event_type="ROLLBACK",
            result="IRREVERSIBLE_BLOCKED",
            details_json={},
            created_at=now,
        )
    )
    db.commit()
    return (
        RollbackResponse(
            trace_id=trace.trace_id,
            agent_id=trace.agent_id,
            step_index=trace.step_index,
            action_name=trace.action_name,
            action_class=trace.action_class,
            execution_status=trace.execution_status,
            rollback_status="IRREVERSIBLE_BLOCKED",
            outcome="IRREVERSIBLE_BLOCKED",
            before_state=before_state,
            after_state=after_state,
            message="Cannot roll back: irreversible action was already executed.",
        ),
        False,
    )


def rollback_action_service(db: Session, api_key: ApiKey, trace_id: str) -> RollbackResponse:
    res, is_error = _rollback_single_trace(db, api_key, trace_id)
    if is_error:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=res.message)
    return res


def confirm_rollback_service(
    db: Session,
    api_key: ApiKey,
    trace_id: str,
) -> RollbackConfirmResponse:
    trace = _get_trace_for_caller(db, api_key, trace_id)
    if trace.rollback_status not in ("ROLLED_BACK", "COMPENSATED"):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Cannot confirm rollback when rollback_status is {trace.rollback_status}",
        )

    if trace.rollback_confirmed_at is not None:
        return RollbackConfirmResponse(
            trace_id=trace.trace_id,
            rollback_status=trace.rollback_status,
            rollback_confirmed_at=ensure_utc(trace.rollback_confirmed_at),
        )

    now = utc_now()
    updated = (
        db.query(ExecutionTrace)
        .filter(
            ExecutionTrace.trace_id == trace_id,
            ExecutionTrace.rollback_confirmed_at.is_(None),
            ExecutionTrace.rollback_status.in_(["ROLLED_BACK", "COMPENSATED"]),
        )
        .update({ExecutionTrace.rollback_confirmed_at: now}, synchronize_session=False)
    )
    db.flush()
    if updated == 1:
        db.add(
            AuditLog(
                id=f"aud_{uuid.uuid4().hex[:14]}",
                workspace_id=api_key.workspace_id,
                trace_id=trace.trace_id,
                chain_id=trace.chain_id,
                actor=_actor_label(api_key),
                event_type="ROLLBACK_CONFIRMED",
                result=trace.rollback_status,
                details_json={},
                created_at=now,
            )
        )
        db.commit()
    db.expire_all()
    trace = _get_trace_for_caller(db, api_key, trace_id)
    return RollbackConfirmResponse(
        trace_id=trace.trace_id,
        rollback_status=trace.rollback_status,
        rollback_confirmed_at=ensure_utc(trace.rollback_confirmed_at),
    )


def _derive_chain_rollback_state(rollback_statuses: list[str], has_failed_step: bool) -> str:
    meaningful = [s for s in rollback_statuses if s != "SKIPPED"]
    if not meaningful:
        return "SKIPPED" if rollback_statuses else "NONE"
    if all(s in ("NONE", "READY") for s in meaningful):
        return "FAILED" if has_failed_step else "NONE"
    if "FAILED" in meaningful:
        return "FAILED"
    processed = [
        s
        for s in meaningful
        if s in ("ROLLED_BACK", "COMPENSATED", "HELD_AND_CANCELLED", "IRREVERSIBLE_BLOCKED")
    ]
    unprocessed = [s for s in meaningful if s == "READY"]
    if "IRREVERSIBLE_BLOCKED" in processed:
        if all(s == "IRREVERSIBLE_BLOCKED" for s in processed) and not unprocessed:
            return "IRREVERSIBLE_BLOCKED"
        return "PARTIAL"
    if unprocessed:
        return "PARTIAL" if processed else ("FAILED" if has_failed_step else "NONE")
    unique = set(processed)
    if len(unique) == 1:
        return next(iter(unique))
    return "ROLLED_BACK"


def list_chains_service(
    db: Session,
    api_key: ApiKey,
    agent_id: Optional[str] = None,
    include_eval: bool = False,
    limit: int = 50,
) -> list[ChainSummaryResponse]:
    enforce_agent_binding(api_key, agent_id)
    effective_agent_id = api_key.bound_agent_id if api_key.role == "agent" else agent_id

    query = db.query(ExecutionTrace).filter(
        ExecutionTrace.workspace_id == api_key.workspace_id,
        ExecutionTrace.chain_id.isnot(None),
    )
    if effective_agent_id is not None:
        query = query.filter(ExecutionTrace.agent_id == effective_agent_id)
    if not include_eval:
        query = query.filter(ExecutionTrace.is_eval.is_(False))

    traces = query.order_by(ExecutionTrace.created_at.asc(), ExecutionTrace.trace_id.asc()).all()
    grouped: dict[str, list[ExecutionTrace]] = {}
    for t in traces:
        if not t.chain_id:
            continue
        grouped.setdefault(t.chain_id, []).append(t)

    summaries: list[ChainSummaryResponse] = []
    for chain_id, steps in grouped.items():
        agent_ids: list[str] = []
        first_at: Optional[datetime] = None
        last_at: Optional[datetime] = None
        has_failed = False
        rollback_statuses: list[str] = []

        for s in steps:
            if s.agent_id not in agent_ids:
                agent_ids.append(s.agent_id)
            ts = ensure_utc(s.created_at)
            if first_at is None or ts < first_at:
                first_at = ts
            if last_at is None or ts > last_at:
                last_at = ts
            if s.execution_status == "FAILED":
                has_failed = True
            rollback_statuses.append(s.rollback_status)

        summaries.append(
            ChainSummaryResponse(
                chain_id=chain_id,
                agent_id=agent_ids[0],
                agent_ids=agent_ids,
                step_count=len(steps),
                first_at=first_at,
                last_at=last_at,
                has_failed_step=has_failed,
                rollback_state=_derive_chain_rollback_state(rollback_statuses, has_failed),
            )
        )

    summaries.sort(key=lambda item: item.last_at, reverse=True)
    return summaries[:limit]


def get_chain_service(db: Session, api_key: ApiKey, chain_id: str) -> ChainResponse:
    query = db.query(ExecutionTrace).filter(
        ExecutionTrace.workspace_id == api_key.workspace_id,
        ExecutionTrace.chain_id == chain_id,
    )
    if api_key.role == "agent":
        query = query.filter(ExecutionTrace.agent_id == api_key.bound_agent_id)

    traces = query.order_by(
        func.coalesce(ExecutionTrace.step_index, 999999).asc(),
        ExecutionTrace.created_at.asc(),
    ).all()
    if not traces:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Chain '{chain_id}' not found",
        )

    return ChainResponse(
        chain_id=chain_id,
        steps=[
            ChainStepResponse(
                trace_id=t.trace_id,
                agent_id=t.agent_id,
                step_index=t.step_index,
                action_name=t.action_name,
                action_class=t.action_class,
                decision=t.decision,
                execution_status=t.execution_status,
                rollback_status=t.rollback_status,
                approval_id=t.approval_id,
                hold_id=t.hold_id,
                created_at=ensure_utc(t.created_at),
                completed_at=ensure_utc(t.completed_at),
                rollback_confirmed_at=ensure_utc(t.rollback_confirmed_at),
            )
            for t in traces
        ],
    )


def rollback_chain_service(
    db: Session,
    api_key: ApiKey,
    chain_id: str,
) -> ChainRollbackResponse:
    query = db.query(ExecutionTrace).filter(
        ExecutionTrace.workspace_id == api_key.workspace_id,
        ExecutionTrace.chain_id == chain_id,
    )
    if api_key.role == "agent":
        query = query.filter(ExecutionTrace.agent_id == api_key.bound_agent_id)

    traces = query.order_by(
        func.coalesce(ExecutionTrace.step_index, -1).desc(),
        ExecutionTrace.created_at.desc(),
    ).all()
    if not traces:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Chain '{chain_id}' not found",
        )

    trace_ids = [t.trace_id for t in traces]
    results: list[RollbackResponse] = []
    for tid in trace_ids:
        res, _is_err = _rollback_single_trace(db, api_key, tid)
        results.append(res)

    return ChainRollbackResponse(chain_id=chain_id, results=results)


def _percentile(sorted_vals: list[float], pct: float) -> float:
    if not sorted_vals:
        return 0.0
    idx = max(0, min(len(sorted_vals) - 1, math.ceil((pct / 100.0) * len(sorted_vals)) - 1))
    return round(sorted_vals[idx], 3)


def get_stats_service(
    db: Session,
    api_key: ApiKey,
    agent_id: Optional[str] = None,
    include_eval: bool = False,
    window: Optional[str] = None,
) -> StatsResponse:
    if api_key.role == "agent":
        if agent_id is not None and agent_id != api_key.bound_agent_id:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Agent stats not found",
            )
        agent_id = api_key.bound_agent_id

    query = db.query(ExecutionTrace).filter(ExecutionTrace.workspace_id == api_key.workspace_id)
    if agent_id is not None:
        query = query.filter(ExecutionTrace.agent_id == agent_id)
    if not include_eval:
        query = query.filter(ExecutionTrace.is_eval.is_(False))

    now = utc_now()
    bucket_step_sec = 0
    bucket_count = 0
    start_bucket: Optional[datetime] = None

    if window == "1h":
        cutoff = now - timedelta(hours=1)
        query = query.filter(ExecutionTrace.created_at >= cutoff)
        end_bucket = now.replace(minute=(now.minute // 5) * 5, second=0, microsecond=0)
        start_bucket = end_bucket - timedelta(minutes=55)
        bucket_step_sec = 300
        bucket_count = 12
    elif window == "24h":
        cutoff = now - timedelta(hours=24)
        query = query.filter(ExecutionTrace.created_at >= cutoff)
        end_bucket = now.replace(minute=0, second=0, microsecond=0)
        start_bucket = end_bucket - timedelta(hours=23)
        bucket_step_sec = 3600
        bucket_count = 24

    traces = query.all()
    counts_by_decision: dict[str, int] = {"ALLOW": 0, "PAUSE": 0, "BLOCK": 0}
    counts_by_rollback_status: dict[str, int] = {}
    counts_per_agent: dict[str, int] = {}
    latencies: list[float] = []

    buckets: list[StatsBucket] = []
    if start_bucket is not None and bucket_count > 0:
        for i in range(bucket_count):
            buckets.append(
                StatsBucket(bucket_start=start_bucket + timedelta(seconds=bucket_step_sec * i))
            )

    for t in traces:
        counts_by_decision[t.decision] = counts_by_decision.get(t.decision, 0) + 1
        counts_by_rollback_status[t.rollback_status] = counts_by_rollback_status.get(t.rollback_status, 0) + 1
        counts_per_agent[t.agent_id] = counts_per_agent.get(t.agent_id, 0) + 1
        latencies.append(float(t.latency_ms))

        if start_bucket is not None and buckets:
            t_dt = ensure_utc(t.created_at)
            idx = max(0, min(bucket_count - 1, int((t_dt - start_bucket).total_seconds() // bucket_step_sec)))
            bucket = buckets[idx]
            if t.decision == "ALLOW":
                bucket.ALLOW += 1
            elif t.decision == "PAUSE":
                bucket.PAUSE += 1
            elif t.decision == "BLOCK":
                bucket.BLOCK += 1
            bucket.total += 1

    latencies.sort()
    return StatsResponse(
        total_traces=len(traces),
        include_eval=include_eval,
        window=window,
        counts_by_decision=counts_by_decision,
        counts_by_rollback_status=counts_by_rollback_status,
        counts_per_agent=counts_per_agent,
        latency_ms=LatencyStats(
            p50=_percentile(latencies, 50),
            p95=_percentile(latencies, 95),
        ),
        buckets=buckets,
    )
