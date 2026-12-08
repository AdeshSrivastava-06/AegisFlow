import hashlib
from sqlalchemy import or_
from sqlalchemy.orm import Session

from backend.app.config import settings
from backend.app.database import utc_now
from backend.app.models import ActionRegistry, Agent, ApiKey, Policy, Workspace

DEMO_ADMIN_KEY_ID = "key_demo_admin"
DEFAULT_GLOBAL_POLICY_ID = "policy_default_global"

SAMPLE_ACTIONS: list[tuple[str, str, str | None, str]] = [
    ("get_order", "REVERSIBLE", None, "Read order details"),
    ("update_stock", "REVERSIBLE", None, "Update inventory count"),
    ("issue_refund", "COMPENSATABLE", "reverse_refund", "Issue a customer refund"),
    ("send_email", "IRREVERSIBLE", None, "Send an external email"),
    ("drop_table", "IRREVERSIBLE", None, "Drop a database table"),
]
DEFAULT_ACTIONS: list[tuple[str, str]] = [
    (action_name, action_class) for action_name, action_class, _, _ in SAMPLE_ACTIONS
]


def hash_api_key(raw_key: str) -> str:
    return hashlib.sha256(raw_key.encode("utf-8")).hexdigest()


def seed_database(db: Session) -> None:
    workspace = db.query(Workspace).filter(Workspace.id == "default").first()
    if workspace is None:
        workspace = Workspace(id="default", name="Default Workspace", created_at=utc_now())
        db.add(workspace)
        db.flush()

    existing_key = db.query(ApiKey).filter(ApiKey.id == DEMO_ADMIN_KEY_ID).first()
    if settings.DEMO_ADMIN_KEY:
        demo_hash = hash_api_key(settings.DEMO_ADMIN_KEY)
        if existing_key is None:
            db.add(
                ApiKey(
                    id=DEMO_ADMIN_KEY_ID,
                    workspace_id="default",
                    name="Demo Admin Key",
                    role="admin",
                    bound_agent_id=None,
                    key_prefix=settings.DEMO_ADMIN_KEY[:10],
                    key_hash=demo_hash,
                    is_active=True,
                    created_at=utc_now(),
                )
            )
        else:
            existing_key.key_hash = demo_hash
            existing_key.key_prefix = settings.DEMO_ADMIN_KEY[:10]
            existing_key.role = "admin"
            existing_key.bound_agent_id = None
            existing_key.is_active = True
    elif existing_key is not None:
        existing_key.is_active = False

    sample_agents = [
        ("support-agent", "Support Agent", "Handles order lookups and customer refunds"),
        ("ops-agent", "Operations Agent", "Manages stock updates and notifications"),
    ]
    for agent_id, name, desc in sample_agents:
        if db.query(Agent).filter(Agent.agent_id == agent_id).first() is None:
            db.add(
                Agent(
                    agent_id=agent_id,
                    workspace_id="default",
                    name=name,
                    description=desc,
                    created_at=utc_now(),
                )
            )

    for action_name, action_class, comp_action, desc in SAMPLE_ACTIONS:
        if db.query(ActionRegistry).filter(ActionRegistry.action_name == action_name).first() is None:
            db.add(
                ActionRegistry(
                    action_name=action_name,
                    workspace_id="default",
                    action_class=action_class,
                    compensating_action=comp_action,
                    description=desc,
                    created_at=utc_now(),
                )
            )

    global_policy = (
        db.query(Policy)
        .filter(
            or_(
                Policy.id == DEFAULT_GLOBAL_POLICY_ID,
                (Policy.workspace_id == "default") & Policy.agent_id.is_(None),
            )
        )
        .first()
    )
    if global_policy is None:
        db.add(
            Policy(
                id=DEFAULT_GLOBAL_POLICY_ID,
                workspace_id="default",
                agent_id=None,
                allow_threshold=35,
                block_threshold=70,
                velocity_limit_per_min=60,
                hold_delay_seconds=60,
                blocked_actions=["drop_table", "delete_all"],
                restricted_fields=["password", "ssn", "api_key"],
                rules=[
                    {
                        "name": "high_refund_approval",
                        "action_name": "issue_refund",
                        "field": "amount",
                        "operator": "gt",
                        "value": 5000,
                        "effect": "PAUSE",
                        "score": 45,
                    },
                    {
                        "name": "max_refund_limit",
                        "action_name": "issue_refund",
                        "field": "amount",
                        "operator": "gt",
                        "value": 50000,
                        "effect": "BLOCK",
                        "score": 90,
                    },
                ],
                updated_at=utc_now(),
            )
        )

    db.commit()
