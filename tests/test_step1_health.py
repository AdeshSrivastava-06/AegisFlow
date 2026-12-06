from backend.app.config import settings
from backend.app.database import SessionLocal
from backend.app.models import ActionRegistry, Agent, ApiKey, Policy, Workspace


def test_health_and_seed(client):
    response = client.get("/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["database"] == "ok"
    if settings.DATABASE_URL.startswith("sqlite"):
        assert body["journal_mode"] == "wal"

    db = SessionLocal()
    try:
        assert db.query(Workspace).filter(Workspace.id == "default").count() == 1
        assert db.query(ApiKey).filter(ApiKey.workspace_id == "default").count() >= 1
        assert db.query(Agent).filter(Agent.workspace_id == "default").count() >= 2
        assert db.query(ActionRegistry).filter(ActionRegistry.workspace_id == "default").count() >= 5
        assert (
            db.query(Policy)
            .filter(Policy.workspace_id == "default", Policy.agent_id.is_(None))
            .count()
            == 1
        )
    finally:
        db.close()
