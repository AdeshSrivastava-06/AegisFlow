import os
import uuid

from backend.app.config import settings
from tests.conftest import INITIAL_REAL_DB_STATE, REAL_DB_PATH, snapshot_file_state


def test_suite_does_not_touch_real_database(client, admin_headers):
    if "AEGISFLOW_TEST_DATABASE_URL" not in os.environ:
        assert REAL_DB_PATH.as_posix() not in settings.DATABASE_URL

    # Write a new agent and trace via the API
    agent_id = f"isolation-check-{uuid.uuid4().hex[:6]}"
    assert client.post(
        "/v1/agents",
        headers=admin_headers,
        json={"agent_id": agent_id, "name": "Isolation Check"},
    ).status_code == 201
    assert client.post(
        "/v1/actions/evaluate",
        headers=admin_headers,
        json={"agent_id": agent_id, "action_name": "get_order", "payload": {"order_id": "ISO-1"}},
    ).status_code == 200

    # Real aegisflow.db must remain completely unchanged (same existence, size, and SHA-256)
    assert snapshot_file_state(REAL_DB_PATH) == INITIAL_REAL_DB_STATE
