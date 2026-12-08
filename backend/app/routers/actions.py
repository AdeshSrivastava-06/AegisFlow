import json
import logging
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from backend.app.auth import enforce_agent_binding, get_current_api_key
from backend.app.config import settings
from backend.app.database import get_db
from backend.app.models import ApiKey
from backend.app.schemas import (
    CompleteRequest,
    CompleteResponse,
    EvaluateRequest,
    EvaluateResponse,
    RollbackConfirmResponse,
    RollbackResponse,
)
from backend.app.services.evaluate import evaluate_action
from backend.app.services.lifecycle import (
    complete_action_service,
    confirm_rollback_service,
    rollback_action_service,
)

router = APIRouter(prefix="/v1/actions", tags=["actions"])
aegis_logger = logging.getLogger("aegisflow.actions")


def _enforce_evaluate_size_limits(body: EvaluateRequest) -> None:
    payload_bytes = len(json.dumps(body.payload, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
    if payload_bytes > settings.MAX_PAYLOAD_BYTES:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"payload exceeds limit ({payload_bytes} > {settings.MAX_PAYLOAD_BYTES} bytes)",
        )
    if body.context_text is not None and len(body.context_text) > settings.MAX_CONTEXT_TEXT_CHARS:
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"context_text exceeds limit ({len(body.context_text)} > {settings.MAX_CONTEXT_TEXT_CHARS} chars)",
        )
    if body.before_state is not None:
        bs_bytes = len(json.dumps(body.before_state, separators=(",", ":"), ensure_ascii=False).encode("utf-8"))
        if bs_bytes > settings.MAX_BEFORE_STATE_BYTES:
            raise HTTPException(
                status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                detail=f"before_state exceeds limit ({bs_bytes} > {settings.MAX_BEFORE_STATE_BYTES} bytes)",
            )


@router.post("/evaluate", response_model=EvaluateResponse)
def evaluate_endpoint(
    body: EvaluateRequest,
    api_key: ApiKey = Depends(get_current_api_key),
    db: Session = Depends(get_db),
):
    enforce_agent_binding(api_key, body.agent_id)
    _enforce_evaluate_size_limits(body)
    any_eval_flag = body.eval_mode or body.eval_skip_velocity or body.eval_force_reversible
    if settings.AEGIS_ALLOW_EVAL_FLAGS and any_eval_flag and api_key.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="eval flags are not allowed for agent API keys",
        )
    res = evaluate_action(db=db, workspace_id=api_key.workspace_id, body=body)
    aegis_logger.info(
        "action_evaluated",
        extra={
            "trace_id": res.trace_id,
            "agent_id": body.agent_id,
            "workspace_id": api_key.workspace_id,
            "action_name": body.action_name,
            "decision": res.decision,
        },
    )
    return res


@router.post("/{trace_id}/complete", response_model=CompleteResponse)
def complete_endpoint(
    trace_id: str,
    body: CompleteRequest,
    api_key: ApiKey = Depends(get_current_api_key),
    db: Session = Depends(get_db),
):
    res = complete_action_service(db=db, api_key=api_key, trace_id=trace_id, body=body)
    aegis_logger.info(
        "action_completed",
        extra={"trace_id": trace_id, "agent_id": api_key.bound_agent_id, "workspace_id": api_key.workspace_id},
    )
    return res


@router.post("/{trace_id}/rollback", response_model=RollbackResponse)
def rollback_endpoint(
    trace_id: str,
    api_key: ApiKey = Depends(get_current_api_key),
    db: Session = Depends(get_db),
):
    res = rollback_action_service(db=db, api_key=api_key, trace_id=trace_id)
    aegis_logger.info(
        "action_rollback_requested",
        extra={"trace_id": trace_id, "agent_id": api_key.bound_agent_id, "workspace_id": api_key.workspace_id},
    )
    return res


@router.post("/{trace_id}/rollback/confirm", response_model=RollbackConfirmResponse)
def confirm_rollback_endpoint(
    trace_id: str,
    api_key: ApiKey = Depends(get_current_api_key),
    db: Session = Depends(get_db),
):
    res = confirm_rollback_service(db=db, api_key=api_key, trace_id=trace_id)
    aegis_logger.info(
        "action_rollback_confirmed",
        extra={"trace_id": trace_id, "agent_id": api_key.bound_agent_id, "workspace_id": api_key.workspace_id},
    )
    return res
