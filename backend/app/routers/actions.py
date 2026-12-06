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


@router.post("/evaluate", response_model=EvaluateResponse)
def evaluate_endpoint(
    body: EvaluateRequest,
    api_key: ApiKey = Depends(get_current_api_key),
    db: Session = Depends(get_db),
):
    enforce_agent_binding(api_key, body.agent_id)
    any_eval_flag = body.eval_mode or body.eval_skip_velocity or body.eval_force_reversible
    if settings.AEGIS_ALLOW_EVAL_FLAGS and any_eval_flag and api_key.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="eval flags are not allowed for agent API keys",
        )
    return evaluate_action(db=db, workspace_id=api_key.workspace_id, body=body)


@router.post("/{trace_id}/complete", response_model=CompleteResponse)
def complete_endpoint(
    trace_id: str,
    body: CompleteRequest,
    api_key: ApiKey = Depends(get_current_api_key),
    db: Session = Depends(get_db),
):
    return complete_action_service(db=db, api_key=api_key, trace_id=trace_id, body=body)


@router.post("/{trace_id}/rollback", response_model=RollbackResponse)
def rollback_endpoint(
    trace_id: str,
    api_key: ApiKey = Depends(get_current_api_key),
    db: Session = Depends(get_db),
):
    return rollback_action_service(db=db, api_key=api_key, trace_id=trace_id)


@router.post("/{trace_id}/rollback/confirm", response_model=RollbackConfirmResponse)
def confirm_rollback_endpoint(
    trace_id: str,
    api_key: ApiKey = Depends(get_current_api_key),
    db: Session = Depends(get_db),
):
    return confirm_rollback_service(db=db, api_key=api_key, trace_id=trace_id)
