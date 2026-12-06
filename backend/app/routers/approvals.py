from typing import Optional
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from backend.app.auth import get_current_api_key, require_admin
from backend.app.database import get_db
from backend.app.models import ApiKey
from backend.app.schemas import ApprovalDecideRequest, ApprovalResponse
from backend.app.services.approvals import (
    decide_approval_service,
    get_approval_service,
    list_approvals_service,
)

router = APIRouter(prefix="/v1/approvals", tags=["approvals"])


@router.get("", response_model=list[ApprovalResponse])
def list_approvals(
    agent_id: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    api_key: ApiKey = Depends(get_current_api_key),
    db: Session = Depends(get_db),
):
    return list_approvals_service(db, api_key, agent_id=agent_id, approval_status=status)


@router.get("/{approval_id}", response_model=ApprovalResponse)
def get_approval(
    approval_id: str,
    api_key: ApiKey = Depends(get_current_api_key),
    db: Session = Depends(get_db),
):
    return get_approval_service(db, api_key, approval_id)


@router.post("/{approval_id}/decide", response_model=ApprovalResponse)
def decide_approval(
    approval_id: str,
    body: ApprovalDecideRequest,
    admin_key: ApiKey = Depends(require_admin),
    db: Session = Depends(get_db),
):
    return decide_approval_service(db, admin_key, approval_id, body)
