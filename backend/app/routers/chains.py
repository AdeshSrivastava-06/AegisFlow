from typing import Optional
from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from backend.app.auth import get_current_api_key
from backend.app.database import get_db
from backend.app.models import ApiKey
from backend.app.schemas import ChainResponse, ChainRollbackResponse, ChainSummaryResponse
from backend.app.services.lifecycle import (
    get_chain_service,
    list_chains_service,
    rollback_chain_service,
)

router = APIRouter(prefix="/v1/chains", tags=["chains"])


@router.get("", response_model=list[ChainSummaryResponse])
def list_chains(
    agent_id: Optional[str] = Query(default=None),
    include_eval: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=200),
    api_key: ApiKey = Depends(get_current_api_key),
    db: Session = Depends(get_db),
):
    return list_chains_service(
        db=db,
        api_key=api_key,
        agent_id=agent_id,
        include_eval=include_eval,
        limit=limit,
    )


@router.get("/{chain_id}", response_model=ChainResponse)
def get_chain(
    chain_id: str,
    api_key: ApiKey = Depends(get_current_api_key),
    db: Session = Depends(get_db),
):
    return get_chain_service(db=db, api_key=api_key, chain_id=chain_id)


@router.post("/{chain_id}/rollback", response_model=ChainRollbackResponse)
def rollback_chain(
    chain_id: str,
    api_key: ApiKey = Depends(get_current_api_key),
    db: Session = Depends(get_db),
):
    return rollback_chain_service(db=db, api_key=api_key, chain_id=chain_id)
