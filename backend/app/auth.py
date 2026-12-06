from typing import Optional
from fastapi import Depends, HTTPException, Security, status
from fastapi.security import APIKeyHeader
from sqlalchemy.orm import Session

from backend.app.database import get_db
from backend.app.models import ApiKey
from backend.app.seed import hash_api_key

api_key_header = APIKeyHeader(name="X-API-Key", auto_error=False)


def get_current_api_key(
    raw_key: Optional[str] = Security(api_key_header),
    db: Session = Depends(get_db),
) -> ApiKey:
    if not raw_key:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing X-API-Key header",
        )
    key_hash = hash_api_key(raw_key)
    api_key = (
        db.query(ApiKey)
        .filter(ApiKey.key_hash == key_hash, ApiKey.is_active.is_(True))
        .first()
    )
    if api_key is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or inactive API key",
        )
    return api_key


def require_admin(api_key: ApiKey = Depends(get_current_api_key)) -> ApiKey:
    if api_key.role != "admin":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Admin role required for this action",
        )
    return api_key


def enforce_agent_binding(api_key: ApiKey, agent_id: Optional[str]) -> None:
    if api_key.role == "agent":
        if agent_id is not None and api_key.bound_agent_id != agent_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Agent API key is bound to another agent_id",
            )
