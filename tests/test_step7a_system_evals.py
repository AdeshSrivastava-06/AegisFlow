import json
import socket
import uuid
import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.config import settings
from backend.app.models import EvalRun
from evals.run_system_evals import (
    _SPAWNED_PROCS,
    _ensure_port_free,
    run_rollback_eval_against_client,
    run_system_evals_cli,
)
from tests.conftest import INITIAL_REAL_DB_STATE, REAL_DB_PATH, snapshot_file_state


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def test_eval_flags_ignored_when_disabled(client, admin_headers):
    agent_id = f"no-eval-flag-{uuid.uuid4().hex[:6]}"
    assert client.post(
        "/v1/agents",
        headers=admin_headers,
        json={"agent_id": agent_id, "name": "Normal Server Agent"},
    ).status_code == 201

    orig = settings.AEGIS_ALLOW_EVAL_FLAGS
    settings.AEGIS_ALLOW_EVAL_FLAGS = False
    try:
        res = client.post(
            "/v1/actions/evaluate",
            headers=admin_headers,
            json={
                "agent_id": agent_id,
                "action_name": "send_email",
                "payload": {"to": "user@example.com"},
                "eval_mode": True,
                "eval_skip_velocity": True,
                "eval_force_reversible": True,
            },
        )
        assert res.status_code == 200
        body = res.json()
        # Normal server ignores eval flags: remains IRREVERSIBLE -> PAUSE and is_eval=False
        assert body["action_class"] == "IRREVERSIBLE"
        assert body["decision"] == "PAUSE"
        assert body["is_eval"] is False
    finally:
        settings.AEGIS_ALLOW_EVAL_FLAGS = orig


def test_rollback_eval_tiny_and_broken_restore_detection(client, admin_headers):
    ok_metrics = run_rollback_eval_against_client(
        client, admin_headers, num_chains=10, seed=42, break_restore=False, verbose=False
    )
    assert ok_metrics["label"] == "synthetic system test, not an accuracy benchmark"
    assert ok_metrics["seed"] == 42
    assert ok_metrics["chains_total"] == 10
    assert ok_metrics["chains_hash_matched"] == 10
    assert ok_metrics["idempotent_chains"] == 10
    held = ok_metrics["by_action_class"]["IRREVERSIBLE_HELD"]
    assert held["no_email_proof"] == held["steps"]

    broken_metrics = run_rollback_eval_against_client(
        client, admin_headers, num_chains=10, seed=42, break_restore=True, verbose=False
    )
    assert broken_metrics["chains_hash_matched"] < 10


def test_system_evals_cli_tiny_and_busy_port(tmp_path, client, admin_headers):
    # Busy port must fail clearly
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as occupied:
        occupied.bind(("127.0.0.1", 0))
        occupied.listen(1)
        busy_port = occupied.getsockname()[1]
        with pytest.raises(RuntimeError, match="already in use"):
            _ensure_port_free("127.0.0.1", busy_port)

    db_path = tmp_path / "eval_test.db"
    results_dir = tmp_path / "results"
    port = _free_port()

    res = run_system_evals_cli(
        seed=42,
        chains=10,
        requests=30,
        warmup=5,
        port=port,
        only="all",
        db_path=db_path,
        results_dir=results_dir,
        include_ml_on=False,
    )

    assert "rollback" in res and "latency" in res
    assert res["rollback"]["metrics_json"]["chains_hash_matched"] == 10
    assert res["latency"]["metrics_json"]["scenarios"]["ml_off_sequential"]["measured_requests"] == 30
    assert res["latency"]["metrics_json"]["scenarios"]["ml_off_10_workers"]["measured_requests"] == 30

    # Verify JSON files written
    json_files = list(results_dir.glob("*.json"))
    assert len(json_files) == 2
    parsed = json.loads(json_files[0].read_text(encoding="utf-8"))
    assert parsed["data_origin"] == "synthetic-system"

    # Verify both eval_runs rows exist in temp eval DB
    ev_engine = create_engine(f"sqlite:///{db_path.as_posix()}", future=True)
    try:
        Session = sessionmaker(bind=ev_engine)
        db = Session()
        try:
            runs = db.query(EvalRun).all()
            assert {r.run_type for r in runs} == {"system_rollback", "system_latency"}
        finally:
            db.close()
    finally:
        ev_engine.dispose()

    # Verify GET /v1/evals permissions (admin 200, agent 403)
    assert client.get("/v1/evals", headers=admin_headers).status_code == 200
    agent_id = f"eval-perm-{uuid.uuid4().hex[:6]}"
    client.post("/v1/agents", headers=admin_headers, json={"agent_id": agent_id, "name": "Perm"})
    agent_key = client.post(
        "/v1/keys",
        headers=admin_headers,
        json={"name": "Perm Key", "role": "agent", "bound_agent_id": agent_id},
    ).json()["raw_key"]
    assert client.get("/v1/evals", headers={"X-API-Key": agent_key}).status_code == 403

    # Real aegisflow.db must remain completely untouched
    assert snapshot_file_state(REAL_DB_PATH) == INITIAL_REAL_DB_STATE


def test_process_cleanup_and_port_free_after_eval(tmp_path):
    _SPAWNED_PROCS.clear()
    db_path = tmp_path / "cleanup_eval.db"
    results_dir = tmp_path / "cleanup_results"
    port = _free_port()

    run_system_evals_cli(
        seed=7,
        chains=3,
        requests=10,
        warmup=2,
        port=port,
        only="all",
        db_path=db_path,
        results_dir=results_dir,
        include_ml_on=False,
    )

    # Every spawned uvicorn subprocess must have exited
    assert len(_SPAWNED_PROCS) == 2
    assert all(proc.poll() is not None for proc in _SPAWNED_PROCS)

    # Eval port must be free again and bindable
    _ensure_port_free("127.0.0.1", port)
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", port))


def test_process_time_header_and_sqlite_pragmas(client, admin_headers):
    from sqlalchemy import text
    from backend.app.database import engine

    res = client.post(
        "/v1/actions/evaluate",
        headers=admin_headers,
        json={
            "agent_id": "support-agent",
            "action_name": "get_order",
            "payload": {"order_id": "ORD-HDR-1"},
        },
    )
    assert res.status_code == 200
    assert "X-Process-Time-Ms" in res.headers
    total_ms = float(res.headers["X-Process-Time-Ms"])
    decision_ms = float(res.json()["latency_ms"])
    assert total_ms >= decision_ms

    if settings.DATABASE_URL.startswith("sqlite"):
        with engine.connect() as conn:
            assert conn.execute(text("PRAGMA journal_mode;")).scalar().lower() == "wal"
            assert int(conn.execute(text("PRAGMA synchronous;")).scalar()) == 1  # NORMAL
            assert int(conn.execute(text("PRAGMA busy_timeout;")).scalar()) == 5000
