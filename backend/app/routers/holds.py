from typing import Optional
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from backend.app.auth import get_current_api_key, require_admin
from backend.app.database import get_db
from backend.app.models import ApiKey
from backend.app.schemas import HoldResponse
from backend.app.services.holds import (
    cancel_hold_service,
    get_hold_service,
    list_holds_service,
    release_hold_service,
)

router = APIRouter(prefix="/v1/holds", tags=["holds"])


@router.get("", response_model=list[HoldResponse])
def list_holds(
    agent_id: Optional[str] = Query(default=None),
    status: Optional[str] = Query(default=None),
    api_key: ApiKey = Depends(get_current_api_key),
    db: Session = Depends(get_db),
):
    return list_holds_service(db, api_key, agent_id=agent_id, hold_status=status)


@router.get("/{hold_id}", response_model=HoldResponse)
def get_hold(
    hold_id: str,
    api_key: ApiKey = Depends(get_current_api_key),
    db: Session = Depends(get_db),
):
    return get_hold_service(db, api_key, hold_id)


@router.post("/{hold_id}/cancel", response_model=HoldResponse)
def cancel_hold(
    hold_id: str,
    admin_key: ApiKey = Depends(require_admin),
    db: Session = Depends(get_db),
):
    return cancel_hold_service(db, admin_key, hold_id)


@router.post("/{hold_id}/release", response_model=HoldResponse)
def release_hold(
    hold_id: str,
    admin_key: ApiKey = Depends(require_admin),
    db: Session = Depends(get_db),
):
    return release_hold_service(db, admin_key, hold_id)
