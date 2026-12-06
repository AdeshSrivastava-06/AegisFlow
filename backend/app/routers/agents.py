from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from backend.app.auth import get_current_api_key, require_admin
from backend.app.database import get_db, utc_now
from backend.app.models import Agent, ApiKey
from backend.app.schemas import AgentCreate, AgentResponse

router = APIRouter(prefix="/v1/agents", tags=["agents"])


@router.post("", response_model=AgentResponse, status_code=status.HTTP_201_CREATED)
def create_agent(
    body: AgentCreate,
    admin_key: ApiKey = Depends(require_admin),
    db: Session = Depends(get_db),
):
    existing = db.query(Agent).filter(Agent.agent_id == body.agent_id).first()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Agent '{body.agent_id}' already exists",
        )

    agent = Agent(
        agent_id=body.agent_id,
        workspace_id=admin_key.workspace_id,
        name=body.name,
        description=body.description,
        created_at=utc_now(),
    )
    db.add(agent)
    db.commit()
    db.refresh(agent)
    return agent


@router.get("", response_model=list[AgentResponse])
def list_agents(
    api_key: ApiKey = Depends(get_current_api_key),
    db: Session = Depends(get_db),
):
    query = db.query(Agent).filter(Agent.workspace_id == api_key.workspace_id)
    if api_key.role == "agent":
        query = query.filter(Agent.agent_id == api_key.bound_agent_id)
    return query.order_by(Agent.created_at.asc()).all()
