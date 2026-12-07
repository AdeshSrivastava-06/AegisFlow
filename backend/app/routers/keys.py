import secrets
import uuid
from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from backend.app.auth import require_admin
from backend.app.database import get_db, utc_now
from backend.app.models import Agent, ApiKey, AuditLog
from backend.app.schemas import ApiKeyCreate, ApiKeyCreateResponse, ApiKeyResponse
from backend.app.seed import hash_api_key

router = APIRouter(prefix="/v1/keys", tags=["keys"])


@router.post("", response_model=ApiKeyCreateResponse, status_code=status.HTTP_201_CREATED)
def create_key(
    body: ApiKeyCreate,
    admin_key: ApiKey = Depends(require_admin),
    db: Session = Depends(get_db),
):
    if body.role == "agent":
        agent = (
            db.query(Agent)
            .filter(
                Agent.agent_id == body.bound_agent_id,
                Agent.workspace_id == admin_key.workspace_id,
            )
            .first()
        )
        if agent is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Agent '{body.bound_agent_id}' not found",
            )

    raw_key = f"af_{secrets.token_urlsafe(24)}"
    key_record = ApiKey(
        id=f"key_{uuid.uuid4().hex[:12]}",
        workspace_id=admin_key.workspace_id,
        name=body.name,
        role=body.role,
        bound_agent_id=body.bound_agent_id,
        key_prefix=raw_key[:10],
        key_hash=hash_api_key(raw_key),
        is_active=True,
        created_at=utc_now(),
    )
    db.add(key_record)
    db.commit()
    db.refresh(key_record)

    return ApiKeyCreateResponse(
        id=key_record.id,
        workspace_id=key_record.workspace_id,
        name=key_record.name,
        role=key_record.role,
        bound_agent_id=key_record.bound_agent_id,
        key_prefix=key_record.key_prefix,
        is_active=key_record.is_active,
        created_at=key_record.created_at,
        raw_key=raw_key,
    )


@router.get("", response_model=list[ApiKeyResponse])
def list_keys(
    admin_key: ApiKey = Depends(require_admin),
    db: Session = Depends(get_db),
):
    return (
        db.query(ApiKey)
        .filter(ApiKey.workspace_id == admin_key.workspace_id)
        .order_by(ApiKey.created_at.desc())
        .all()
    )


@router.post("/{key_id}/deactivate", response_model=ApiKeyResponse)
def deactivate_key(
    key_id: str,
    admin_key: ApiKey = Depends(require_admin),
    db: Session = Depends(get_db),
):
    key_record = (
        db.query(ApiKey)
        .filter(
            ApiKey.id == key_id,
            ApiKey.workspace_id == admin_key.workspace_id,
        )
        .first()
    )
    if key_record is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"API key '{key_id}' not found",
        )

    if not key_record.is_active:
        return key_record

    if key_record.role == "admin":
        active_admins = (
            db.query(ApiKey)
            .filter(
                ApiKey.workspace_id == admin_key.workspace_id,
                ApiKey.role == "admin",
                ApiKey.is_active.is_(True),
            )
            .count()
        )
        if active_admins <= 1:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="Cannot deactivate the last active admin key",
            )

    now = utc_now()
    updated = (
        db.query(ApiKey)
        .filter(
            ApiKey.id == key_id,
            ApiKey.workspace_id == admin_key.workspace_id,
            ApiKey.is_active.is_(True),
        )
        .update({ApiKey.is_active: False}, synchronize_session=False)
    )
    if updated == 1:
        db.add(
            AuditLog(
                id=f"aud_{uuid.uuid4().hex[:14]}",
                workspace_id=admin_key.workspace_id,
                trace_id=None,
                chain_id=None,
                actor=f"{admin_key.name} ({admin_key.id})",
                event_type="KEY_DEACTIVATED",
                result="DEACTIVATED",
                details_json={
                    "key_id": key_record.id,
                    "key_prefix": key_record.key_prefix,
                    "role": key_record.role,
                    "bound_agent_id": key_record.bound_agent_id,
                },
                created_at=now,
            )
        )
        db.commit()

    db.expire_all()
    key_record = (
        db.query(ApiKey)
        .filter(ApiKey.id == key_id, ApiKey.workspace_id == admin_key.workspace_id)
        .one()
    )
    return key_record
