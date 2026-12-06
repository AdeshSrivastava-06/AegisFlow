from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from backend.app.auth import get_current_api_key
from backend.app.database import get_db
from backend.app.models import ApiKey
from backend.app.schemas import ChainResponse, ChainRollbackResponse
from backend.app.services.lifecycle import get_chain_service, rollback_chain_service

router = APIRouter(prefix="/v1/chains", tags=["chains"])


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
