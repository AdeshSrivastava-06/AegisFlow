from typing import Literal, Optional
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from backend.app.auth import get_current_api_key
from backend.app.database import get_db
from backend.app.models import ApiKey
from backend.app.schemas import StatsResponse
from backend.app.services.lifecycle import get_stats_service

router = APIRouter(prefix="/v1/stats", tags=["stats"])


@router.get("", response_model=StatsResponse)
def get_stats(
    agent_id: Optional[str] = Query(default=None),
    include_eval: bool = Query(default=False),
    window: Optional[Literal["1h", "24h"]] = Query(default=None),
    api_key: ApiKey = Depends(get_current_api_key),
    db: Session = Depends(get_db),
):
    return get_stats_service(
        db=db,
        api_key=api_key,
        agent_id=agent_id,
        include_eval=include_eval,
        window=window,
    )
