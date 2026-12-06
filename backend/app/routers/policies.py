import uuid
from typing import Optional
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session

from backend.app.auth import enforce_agent_binding, get_current_api_key, require_admin
from backend.app.database import get_db, utc_now
from backend.app.models import Agent, ApiKey, Policy
from backend.app.risk_engine import EffectivePolicy
from backend.app.schemas import PolicyResponse, PolicyUpdate

router = APIRouter(prefix="/v1/policies", tags=["policies"])


def merge_rules(global_rules: list[dict], agent_rules: list[dict]) -> list[dict]:
    merged: dict[str, dict] = {}
    order: list[str] = []
    for rule in global_rules:
        name = rule["name"]
        merged[name] = rule
        order.append(name)
    for rule in agent_rules:
        name = rule["name"]
        if name not in merged:
            order.append(name)
        merged[name] = rule
    return [merged[name] for name in order]


def get_merged_policy(
    db: Session,
    workspace_id: str,
    agent_id: Optional[str],
) -> tuple[Policy, EffectivePolicy, bool]:
    global_policy = (
        db.query(Policy)
        .filter(Policy.workspace_id == workspace_id, Policy.agent_id.is_(None))
        .first()
    )
    if global_policy is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Global policy not found",
        )

    if agent_id is not None:
        agent_policy = (
            db.query(Policy)
            .filter(Policy.workspace_id == workspace_id, Policy.agent_id == agent_id)
            .first()
        )
        if agent_policy is not None:
            effective = EffectivePolicy(
                allow_threshold=agent_policy.allow_threshold,
                block_threshold=agent_policy.block_threshold,
                velocity_limit_per_min=agent_policy.velocity_limit_per_min,
                hold_delay_seconds=agent_policy.hold_delay_seconds,
                blocked_actions=list(agent_policy.blocked_actions or []),
                restricted_fields=list(agent_policy.restricted_fields or []),
                rules=merge_rules(global_policy.rules or [], agent_policy.rules or []),
            )
            return agent_policy, effective, True

    effective = EffectivePolicy(
        allow_threshold=global_policy.allow_threshold,
        block_threshold=global_policy.block_threshold,
        velocity_limit_per_min=global_policy.velocity_limit_per_min,
        hold_delay_seconds=global_policy.hold_delay_seconds,
        blocked_actions=list(global_policy.blocked_actions or []),
        restricted_fields=list(global_policy.restricted_fields or []),
        rules=list(global_policy.rules or []),
    )
    return global_policy, effective, False


@router.get("", response_model=PolicyResponse)
def get_policy(
    agent_id: Optional[str] = Query(default=None),
    api_key: ApiKey = Depends(get_current_api_key),
    db: Session = Depends(get_db),
):
    if api_key.role == "agent" and agent_id is None:
        agent_id = api_key.bound_agent_id
    enforce_agent_binding(api_key, agent_id)

    policy, effective, is_override = get_merged_policy(db, api_key.workspace_id, agent_id)
    return PolicyResponse(
        id=policy.id,
        workspace_id=policy.workspace_id,
        agent_id=policy.agent_id,
        scope="agent" if policy.agent_id is not None else "global",
        is_override=is_override,
        allow_threshold=effective.allow_threshold,
        block_threshold=effective.block_threshold,
        velocity_limit_per_min=effective.velocity_limit_per_min,
        hold_delay_seconds=effective.hold_delay_seconds,
        blocked_actions=effective.blocked_actions,
        restricted_fields=effective.restricted_fields,
        rules=effective.rules,
        updated_at=policy.updated_at,
    )


@router.put("", response_model=PolicyResponse)
def update_policy(
    body: PolicyUpdate,
    agent_id: Optional[str] = Query(default=None),
    admin_key: ApiKey = Depends(require_admin),
    db: Session = Depends(get_db),
):
    target_agent_id = agent_id if agent_id is not None else body.agent_id

    if target_agent_id is not None:
        agent = (
            db.query(Agent)
            .filter(
                Agent.agent_id == target_agent_id,
                Agent.workspace_id == admin_key.workspace_id,
            )
            .first()
        )
        if agent is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Agent '{target_agent_id}' not found",
            )
        policy = (
            db.query(Policy)
            .filter(
                Policy.workspace_id == admin_key.workspace_id,
                Policy.agent_id == target_agent_id,
            )
            .first()
        )
    else:
        policy = (
            db.query(Policy)
            .filter(
                Policy.workspace_id == admin_key.workspace_id,
                Policy.agent_id.is_(None),
            )
            .first()
        )

    rules_data = [rule.model_dump() for rule in body.rules]
    now = utc_now()

    if policy is None:
        policy = Policy(
            id=f"policy_{uuid.uuid4().hex[:12]}",
            workspace_id=admin_key.workspace_id,
            agent_id=target_agent_id,
            allow_threshold=body.allow_threshold,
            block_threshold=body.block_threshold,
            velocity_limit_per_min=body.velocity_limit_per_min,
            hold_delay_seconds=body.hold_delay_seconds,
            blocked_actions=body.blocked_actions,
            restricted_fields=body.restricted_fields,
            rules=rules_data,
            updated_at=now,
        )
        db.add(policy)
    else:
        policy.allow_threshold = body.allow_threshold
        policy.block_threshold = body.block_threshold
        policy.velocity_limit_per_min = body.velocity_limit_per_min
        policy.hold_delay_seconds = body.hold_delay_seconds
        policy.blocked_actions = body.blocked_actions
        policy.restricted_fields = body.restricted_fields
        policy.rules = rules_data
        policy.updated_at = now

    db.commit()
    db.refresh(policy)

    return PolicyResponse(
        id=policy.id,
        workspace_id=policy.workspace_id,
        agent_id=policy.agent_id,
        scope="agent" if policy.agent_id is not None else "global",
        is_override=policy.agent_id is not None,
        allow_threshold=policy.allow_threshold,
        block_threshold=policy.block_threshold,
        velocity_limit_per_min=policy.velocity_limit_per_min,
        hold_delay_seconds=policy.hold_delay_seconds,
        blocked_actions=policy.blocked_actions or [],
        restricted_fields=policy.restricted_fields or [],
        rules=policy.rules or [],
        updated_at=policy.updated_at,
    )
