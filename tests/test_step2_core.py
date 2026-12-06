import uuid


def test_auth_required_on_v1(client):
    res = client.get("/v1/agents")
    assert res.status_code == 401

    res_bad = client.get("/v1/agents", headers={"X-API-Key": "invalid-key"})
    assert res_bad.status_code == 401


def test_agents_and_keys_role_binding(client, admin_headers):
    agent_id = f"billing-agent-{uuid.uuid4().hex[:6]}"
    res = client.post(
        "/v1/agents",
        headers=admin_headers,
        json={"agent_id": agent_id, "name": "Billing Agent", "description": "Handles invoices"},
    )
    assert res.status_code == 201
    assert res.json()["agent_id"] == agent_id

    dup = client.post(
        "/v1/agents",
        headers=admin_headers,
        json={"agent_id": agent_id, "name": "Dup"},
    )
    assert dup.status_code == 409

    # Create agent-scoped API key
    key_res = client.post(
        "/v1/keys",
        headers=admin_headers,
        json={"name": "Billing Key", "role": "agent", "bound_agent_id": agent_id},
    )
    assert key_res.status_code == 201
    key_body = key_res.json()
    raw_agent_key = key_body["raw_key"]
    assert raw_agent_key.startswith("af_")
    assert key_body["role"] == "agent"
    assert key_body["bound_agent_id"] == agent_id

    # List keys must not expose raw_key or key_hash
    list_keys = client.get("/v1/keys", headers=admin_headers)
    assert list_keys.status_code == 200
    for item in list_keys.json():
        assert "raw_key" not in item
        assert "key_hash" not in item

    agent_headers = {"X-API-Key": raw_agent_key}

    # Agent key cannot access admin endpoints
    assert client.post("/v1/agents", headers=agent_headers, json={"agent_id": "x", "name": "X"}).status_code == 403
    assert client.post("/v1/keys", headers=agent_headers, json={"name": "k", "role": "admin"}).status_code == 403
    assert client.get("/v1/keys", headers=agent_headers).status_code == 403

    # Agent key sees only its bound agent
    agents_for_agent = client.get("/v1/agents", headers=agent_headers)
    assert agents_for_agent.status_code == 200
    assert [a["agent_id"] for a in agents_for_agent.json()] == [agent_id]

    # Agent key requesting another agent's policy is rejected
    other_policy = client.get("/v1/policies?agent_id=support-agent", headers=agent_headers)
    assert other_policy.status_code == 403

    own_policy = client.get(f"/v1/policies?agent_id={agent_id}", headers=agent_headers)
    assert own_policy.status_code == 200


def test_action_registry_and_policies(client, admin_headers):
    # Action registry validation + upsert
    bad_comp = client.post(
        "/v1/action-registry",
        headers=admin_headers,
        json={"action_name": "charge_card", "action_class": "COMPENSATABLE"},
    )
    assert bad_comp.status_code == 422

    action_name = f"charge_card_{uuid.uuid4().hex[:6]}"
    ok_comp = client.post(
        "/v1/action-registry",
        headers=admin_headers,
        json={
            "action_name": action_name,
            "action_class": "COMPENSATABLE",
            "compensating_action": "void_charge",
            "description": "Charge customer card",
        },
    )
    assert ok_comp.status_code == 200
    assert ok_comp.json()["compensating_action"] == "void_charge"

    reg_list = client.get("/v1/action-registry", headers=admin_headers)
    assert reg_list.status_code == 200
    names = {item["action_name"] for item in reg_list.json()}
    assert {"get_order", "issue_refund", "update_stock", "send_email", "drop_table", action_name}.issubset(names)

    # Generic configurable policy rules per agent
    custom_policy = {
        "allow_threshold": 30,
        "block_threshold": 75,
        "velocity_limit_per_min": 20,
        "hold_delay_seconds": 45,
        "blocked_actions": ["drop_table"],
        "restricted_fields": ["ssn", "secret_token"],
        "rules": [
            {
                "name": "custom_total_check",
                "action_name": action_name,
                "field": "order.total_rs",
                "operator": "gte",
                "value": 10000,
                "effect": "PAUSE",
                "score": 50,
            }
        ],
    }
    put_res = client.put("/v1/policies?agent_id=ops-agent", headers=admin_headers, json=custom_policy)
    assert put_res.status_code == 200
    put_body = put_res.json()
    assert put_body["scope"] == "agent"
    assert put_body["is_override"] is True
    assert put_body["rules"][0]["field"] == "order.total_rs"

    get_override = client.get("/v1/policies?agent_id=ops-agent", headers=admin_headers)
    assert get_override.status_code == 200
    assert get_override.json()["hold_delay_seconds"] == 45

    get_global = client.get("/v1/policies", headers=admin_headers)
    assert get_global.status_code == 200
    assert get_global.json()["scope"] == "global"


def test_seed_idempotent_across_demo_key_changes(tmp_path):
    from fastapi.testclient import TestClient
    from sqlalchemy.orm import sessionmaker

    from backend.app.config import settings
    from backend.app.database import Base, create_db_engine, get_db
    from backend.app.main import app
    from backend.app.seed import seed_database

    db_file = tmp_path / "seed_rotation.db"
    test_engine = create_db_engine(f"sqlite:///{db_file.as_posix()}")
    TestSession = sessionmaker(autocommit=False, autoflush=False, bind=test_engine, future=True)
    Base.metadata.create_all(bind=test_engine)

    def override_get_db():
        db = TestSession()
        try:
            yield db
        finally:
            db.close()

    original_demo_key = settings.DEMO_ADMIN_KEY
    app.dependency_overrides[get_db] = override_get_db
    tc = TestClient(app)
    try:
        # First seed with first key
        settings.DEMO_ADMIN_KEY = "demo-key-alpha-001"
        db = TestSession()
        try:
            seed_database(db)
        finally:
            db.close()

        assert tc.get("/v1/agents", headers={"X-API-Key": "demo-key-alpha-001"}).status_code == 200

        # Second seed on same DB file with rotated key
        settings.DEMO_ADMIN_KEY = "demo-key-beta-002"
        db = TestSession()
        try:
            seed_database(db)
        finally:
            db.close()

        assert tc.get("/v1/agents", headers={"X-API-Key": "demo-key-alpha-001"}).status_code == 401
        assert tc.get("/v1/agents", headers={"X-API-Key": "demo-key-beta-002"}).status_code == 200

        # Third seed with empty DEMO_ADMIN_KEY deactivates the demo key
        settings.DEMO_ADMIN_KEY = ""
        db = TestSession()
        try:
            seed_database(db)
        finally:
            db.close()

        assert tc.get("/v1/agents", headers={"X-API-Key": "demo-key-beta-002"}).status_code == 401
    finally:
        app.dependency_overrides.clear()
        settings.DEMO_ADMIN_KEY = original_demo_key
        test_engine.dispose()
