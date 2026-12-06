from fastapi import APIRouter, Depends, status
from sqlalchemy.orm import Session

from backend.app.auth import get_current_api_key, require_admin
from backend.app.database import get_db, utc_now
from backend.app.models import ActionRegistry, ApiKey
from backend.app.schemas import ActionRegistryCreate, ActionRegistryResponse

router = APIRouter(prefix="/v1/action-registry", tags=["action-registry"])


@router.get("", response_model=list[ActionRegistryResponse])
def list_actions(
    api_key: ApiKey = Depends(get_current_api_key),
    db: Session = Depends(get_db),
):
    return (
        db.query(ActionRegistry)
        .filter(ActionRegistry.workspace_id == api_key.workspace_id)
        .order_by(ActionRegistry.action_name.asc())
        .all()
    )


@router.post("", response_model=ActionRegistryResponse, status_code=status.HTTP_200_OK)
def upsert_action(
    body: ActionRegistryCreate,
    admin_key: ApiKey = Depends(require_admin),
    db: Session = Depends(get_db),
):
    existing = (
        db.query(ActionRegistry)
        .filter(
            ActionRegistry.action_name == body.action_name,
            ActionRegistry.workspace_id == admin_key.workspace_id,
        )
        .first()
    )
    comp_action = body.compensating_action if body.action_class == "COMPENSATABLE" else None

    if existing is not None:
        existing.action_class = body.action_class
        existing.compensating_action = comp_action
        existing.description = body.description
        db.commit()
        db.refresh(existing)
        return existing

    entry = ActionRegistry(
        action_name=body.action_name,
        workspace_id=admin_key.workspace_id,
        action_class=body.action_class,
        compensating_action=comp_action,
        description=body.description,
        created_at=utc_now(),
    )
    db.add(entry)
    db.commit()
    db.refresh(entry)
    return entry
