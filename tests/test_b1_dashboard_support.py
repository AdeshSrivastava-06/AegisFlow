from datetime import datetime, timezone
import json
import time
import uuid

from backend.app.config import parse_allowed_origins
from backend.app.database import SessionLocal
from backend.app.models import ApiKey, AuditLog, ExecutionTrace, HoldQueue


def _new_agent(client, admin_headers, prefix="b1-agent"):
    agent_id = f"{prefix}-{uuid.uuid4().hex[:6]}"
    res = client.post(
        "/v1/agents",
        headers=admin_headers,
        json={"agent_id": agent_id, "name": f"Agent {agent_id}"},
    )
    assert res.status_code == 201
    return agent_id


def test_chains_summary_and_agent_scoping(client, admin_headers):
    agent_a = _new_agent(client, admin_headers, "chain-a")
    agent_b = _new_agent(client, admin_headers, "chain-b")

    key_a = client.post(
        "/v1/keys",
        headers=admin_headers,
        json={"name": "Chain A Key", "role": "agent", "bound_agent_id": agent_a},
    ).json()["raw_key"]
    headers_a = {"X-API-Key": key_a}

    chain_a = f"ch-a-{uuid.uuid4().hex[:6]}"
    chain_b = f"ch-b-{uuid.uuid4().hex[:6]}"

    # Two steps for agent_a, step 2 fails and is rolled back
    s0 = client.post(
        "/v1/actions/evaluate",
        headers=admin_headers,
        json={
            "agent_id": agent_a,
            "action_name": "update_stock",
            "payload": {"sku": "S1", "delta": -1},
            "before_state": {"qty": 10},
            "chain_id": chain_a,
            "step_index": 0,
        },
    ).json()
    client.post(
        f"/v1/actions/{s0['trace_id']}/complete",
        headers=admin_headers,
        json={"status": "SUCCESS", "after_state": {"qty": 9}},
    )

    s1 = client.post(
        "/v1/actions/evaluate",
        headers=admin_headers,
        json={
            "agent_id": agent_a,
            "action_name": "update_stock",
            "payload": {"sku": "S2", "delta": -1},
            "before_state": {"qty": 5},
            "chain_id": chain_a,
            "step_index": 1,
        },
    ).json()
    client.post(
        f"/v1/actions/{s1['trace_id']}/complete",
        headers=admin_headers,
        json={"status": "FAILED"},
    )

    # Check chain summary before rollback
    res_before = client.get(f"/v1/chains?agent_id={agent_a}", headers=admin_headers)
    assert res_before.status_code == 200
    found = next(c for c in res_before.json() if c["chain_id"] == chain_a)
    assert found["agent_id"] == agent_a
    assert found["step_count"] == 2
    assert found["has_failed_step"] is True
    assert found["rollback_state"] == "FAILED"
    assert found["first_at"] <= found["last_at"]

    # Rollback chain_a
    rb = client.post(f"/v1/chains/{chain_a}/rollback", headers=admin_headers)
    assert rb.status_code == 200

    res_after = client.get(f"/v1/chains?agent_id={agent_a}", headers=headers_a)
    assert res_after.status_code == 200
    found_after = next(c for c in res_after.json() if c["chain_id"] == chain_a)
    assert found_after["rollback_state"] == "ROLLED_BACK"

    # Second chain on agent_b
    client.post(
        "/v1/actions/evaluate",
        headers=admin_headers,
        json={
            "agent_id": agent_b,
            "action_name": "get_order",
            "payload": {"order_id": "O1"},
            "chain_id": chain_b,
            "step_index": 0,
        },
    )
    # Agent A key cannot query agent B chains
    assert client.get(f"/v1/chains?agent_id={agent_b}", headers=headers_a).status_code == 403
    assert all(c["agent_id"] == agent_a for c in client.get("/v1/chains", headers=headers_a).json())


def test_audit_endpoint_filters_and_permissions(client, admin_headers):
    agent_id = _new_agent(client, admin_headers, "aud-agent")
    key_res = client.post(
        "/v1/keys",
        headers=admin_headers,
        json={"name": "Audit Agent Key", "role": "agent", "bound_agent_id": agent_id},
    ).json()
    agent_headers = {"X-API-Key": key_res["raw_key"]}

    # Agent key cannot read /v1/audit
    assert client.get("/v1/audit", headers=agent_headers).status_code == 403

    chain_id = f"aud-ch-{uuid.uuid4().hex[:6]}"
    ev = client.post(
        "/v1/actions/evaluate",
        headers=admin_headers,
        json={
            "agent_id": agent_id,
            "action_name": "update_stock",
            "payload": {"sku": "AUD", "delta": -1},
            "before_state": {"qty": 10},
            "chain_id": chain_id,
            "step_index": 0,
        },
    ).json()
    client.post(
        f"/v1/actions/{ev['trace_id']}/complete",
        headers=admin_headers,
        json={"status": "SUCCESS", "after_state": {"qty": 9}},
    )
    client.post(f"/v1/actions/{ev['trace_id']}/rollback", headers=admin_headers)

    by_trace = client.get(f"/v1/audit?trace_id={ev['trace_id']}&limit=10", headers=admin_headers)
    assert by_trace.status_code == 200
    rows = by_trace.json()
    assert len(rows) >= 1
    assert all(r["trace_id"] == ev["trace_id"] for r in rows)

    by_chain = client.get(f"/v1/audit?chain_id={chain_id}", headers=admin_headers)
    assert by_chain.status_code == 200
    assert any(r["chain_id"] == chain_id for r in by_chain.json())


def test_keys_list_deactivate_audit_and_last_admin_guard(client, admin_headers):
    agent_id = _new_agent(client, admin_headers, "key-guard")

    # Create a temporary admin key and an agent key
    temp_admin = client.post(
        "/v1/keys",
        headers=admin_headers,
        json={"name": "Temp Admin Key", "role": "admin"},
    ).json()
    temp_agent = client.post(
        "/v1/keys",
        headers=admin_headers,
        json={"name": "Temp Agent Key", "role": "agent", "bound_agent_id": agent_id},
    ).json()

    # GET /v1/keys exposes role and bound_agent_id
    keys_list = client.get("/v1/keys", headers=admin_headers)
    assert keys_list.status_code == 200
    agent_entry = next(k for k in keys_list.json() if k["id"] == temp_agent["id"])
    assert agent_entry["role"] == "agent"
    assert agent_entry["bound_agent_id"] == agent_id

    # Agent key cannot deactivate
    assert (
        client.post(
            f"/v1/keys/{temp_agent['id']}/deactivate",
            headers={"X-API-Key": temp_agent["raw_key"]},
        ).status_code
        == 403
    )

    # Deactivate agent key (idempotent) -> fails auth afterward
    deact_ag = client.post(f"/v1/keys/{temp_agent['id']}/deactivate", headers=admin_headers)
    assert deact_ag.status_code == 200
    assert deact_ag.json()["is_active"] is False
    assert (
        client.post(f"/v1/keys/{temp_agent['id']}/deactivate", headers=admin_headers).status_code
        == 200
    )
    assert (
        client.get("/v1/agents", headers={"X-API-Key": temp_agent["raw_key"]}).status_code
        == 401
    )

    # Deactivate extra active admin keys down to the last active admin key
    all_keys = client.get("/v1/keys", headers=admin_headers).json()
    other_active_admins = [
        k for k in all_keys if k["role"] == "admin" and k["is_active"] and k["id"] != "key_demo_admin"
    ]
    for k in other_active_admins:
        res = client.post(f"/v1/keys/{k['id']}/deactivate", headers=admin_headers)
        assert res.status_code == 200

    # Refuses 409 on last active admin key
    last_admin_res = client.post("/v1/keys/key_demo_admin/deactivate", headers=admin_headers)
    assert last_admin_res.status_code == 409

    # Verify AuditLog never stores raw key or key hash, only key_id & key_prefix
    audit_res = client.get("/v1/audit?limit=20", headers=admin_headers)
    assert audit_res.status_code == 200
    deact_audits = [a for a in audit_res.json() if a["event_type"] == "KEY_DEACTIVATED"]
    assert len(deact_audits) >= 1
    serialized = json.dumps(deact_audits)
    assert temp_agent["raw_key"] not in serialized
    assert temp_admin["raw_key"] not in serialized
    db = SessionLocal()
    try:
        agent_hash = db.query(ApiKey).filter(ApiKey.id == temp_agent["id"]).one().key_hash
    finally:
        db.close()
    assert agent_hash not in serialized
    assert any(a["details"].get("key_id") == temp_agent["id"] and a["details"].get("key_prefix") == temp_agent["key_prefix"] for a in deact_audits)


def test_traces_pagination_status_filter_and_state_diff(client, admin_headers):
    agent_id = _new_agent(client, admin_headers, "trace-pg")
    created_ids = []
    for i in range(4):
        ev = client.post(
            "/v1/actions/evaluate",
            headers=admin_headers,
            json={
                "agent_id": agent_id,
                "action_name": "update_stock",
                "payload": {"sku": f"PG-{i}", "delta": -1},
                "before_state": {"qty": 10 + i},
            },
        ).json()
        created_ids.append(ev["trace_id"])
        if i % 2 == 0:
            client.post(
                f"/v1/actions/{ev['trace_id']}/complete",
                headers=admin_headers,
                json={"status": "SUCCESS", "after_state": {"qty": 9 + i}},
            )

    # Confirm before_state and after_state on GET /v1/traces/{id}
    detail = client.get(f"/v1/traces/{created_ids[0]}", headers=admin_headers)
    assert detail.status_code == 200
    assert detail.json()["before_state"] == {"qty": 10}
    assert detail.json()["after_state"] == {"qty": 9}

    # Status filter
    succ = client.get(f"/v1/traces?agent_id={agent_id}&status=SUCCESS", headers=admin_headers)
    assert succ.status_code == 200
    assert len(succ.json()) == 2
    assert all(t["execution_status"] == "SUCCESS" for t in succ.json())

    # Cursor pagination (limit=2 -> 2 pages via params={...}, plus raw cursor path & malformed cursor)
    page1 = client.get("/v1/traces", headers=admin_headers, params={"agent_id": agent_id, "limit": 2})
    assert page1.status_code == 200
    assert len(page1.json()) == 2
    next_cursor = page1.headers.get("X-Next-Cursor")
    assert next_cursor
    assert "+" not in next_cursor and "/" not in next_cursor and "=" not in next_cursor

    page2 = client.get(
        "/v1/traces",
        headers=admin_headers,
        params={"agent_id": agent_id, "limit": 2, "cursor": next_cursor},
    )
    assert page2.status_code == 200
    assert len(page2.json()) == 2
    all_page_ids = [t["trace_id"] for t in page1.json()] + [t["trace_id"] for t in page2.json()]
    assert len(set(all_page_ids)) == 4
    assert set(all_page_ids) == set(created_ids)

    # Raw unencoded cursor in query string also works
    page2_raw = client.get(
        f"/v1/traces?agent_id={agent_id}&limit=2&cursor={next_cursor}",
        headers=admin_headers,
    )
    assert page2_raw.status_code == 200
    assert [t["trace_id"] for t in page2_raw.json()] == [t["trace_id"] for t in page2.json()]

    # Malformed cursor returns 400 with JSON detail
    bad_cursor = client.get(
        "/v1/traces",
        headers=admin_headers,
        params={"agent_id": agent_id, "cursor": "not-a-valid-cursor!!"},
    )
    assert bad_cursor.status_code == 400
    assert "detail" in bad_cursor.json()

    # Tie-break stability when multiple traces share the exact same created_at timestamp
    tie_agent = _new_agent(client, admin_headers, "trace-tie")
    shared_ts = datetime(2026, 12, 7, 12, 0, 0, 123456, tzinfo=timezone.utc)
    db = SessionLocal()
    try:
        for t_id in ("tr_tie_a", "tr_tie_b", "tr_tie_c"):
            db.add(
                ExecutionTrace(
                    trace_id=f"{t_id}_{tie_agent[-4:]}",
                    workspace_id="default",
                    agent_id=tie_agent,
                    action_name="get_order",
                    action_class="REVERSIBLE",
                    payload_json={"order_id": t_id},
                    risk_score=0,
                    decision="ALLOW",
                    explanation_json={"decided_by": "policy:allow", "triggered_rules": [], "signals": [], "summary": ""},
                    execution_status="PENDING",
                    rollback_status="NONE",
                    is_eval=False,
                    latency_ms=1.0,
                    created_at=shared_ts,
                )
            )
        db.commit()
    finally:
        db.close()

    seen_tie_ids = []
    cur = None
    for _ in range(3):
        p = {"agent_id": tie_agent, "limit": 1}
        if cur:
            p["cursor"] = cur
        res = client.get("/v1/traces", headers=admin_headers, params=p)
        assert res.status_code == 200
        items = res.json()
        assert len(items) == 1
        seen_tie_ids.append(items[0]["trace_id"])
        cur = res.headers.get("X-Next-Cursor")
    assert len(set(seen_tie_ids)) == 3
    assert seen_tie_ids == sorted(seen_tie_ids, reverse=True)
    assert cur is None


def test_holds_seconds_remaining_and_no_db_writes_on_reads(client, admin_headers):
    agent_id = _new_agent(client, admin_headers, "hold-read")
    client.put(
        f"/v1/policies?agent_id={agent_id}",
        headers=admin_headers,
        json={
            "allow_threshold": 35,
            "block_threshold": 70,
            "velocity_limit_per_min": 60,
            "hold_delay_seconds": 1,
            "blocked_actions": ["drop_table"],
            "restricted_fields": [],
            "rules": [],
        },
    )

    ev = client.post(
        "/v1/actions/evaluate",
        headers=admin_headers,
        json={"agent_id": agent_id, "action_name": "send_email", "payload": {"to": "r@x.com"}},
    ).json()
    apr = client.post(
        f"/v1/approvals/{ev['approval_id']}/decide",
        headers=admin_headers,
        json={"decision": "APPROVE"},
    ).json()
    hold_id = apr["hold_id"]

    # While still HELD, seconds_remaining >= 0 and matches across holds, trace, approval
    h_detail = client.get(f"/v1/holds/{hold_id}", headers=admin_headers).json()
    assert h_detail["seconds_remaining"] >= 0

    # Wait for expiry
    time.sleep(1.2)

    db = SessionLocal()
    try:
        audit_count_before = db.query(AuditLog).count()
    finally:
        db.close()

    # Perform all read calls
    h_list = client.get(f"/v1/holds?agent_id={agent_id}", headers=admin_headers).json()
    h_one = client.get(f"/v1/holds/{hold_id}", headers=admin_headers).json()
    tr_list = client.get(f"/v1/traces?agent_id={agent_id}", headers=admin_headers).json()
    tr_one = client.get(f"/v1/traces/{ev['trace_id']}", headers=admin_headers).json()
    ap_list = client.get(f"/v1/approvals?agent_id={agent_id}", headers=admin_headers).json()
    ap_one = client.get(f"/v1/approvals/{ev['approval_id']}", headers=admin_headers).json()
    _ = client.get("/v1/keys", headers=admin_headers)
    _ = client.get("/v1/audit", headers=admin_headers)
    _ = client.get(f"/v1/chains?agent_id={agent_id}", headers=admin_headers)
    _ = client.get(f"/v1/stats?agent_id={agent_id}&window=1h", headers=admin_headers)

    # All views agree identically on READY_TO_EXECUTE and seconds_remaining == 0
    h_from_list = next(h for h in h_list if h["hold_id"] == hold_id)
    tr_from_list = next(t for t in tr_list if t["trace_id"] == ev["trace_id"])
    ap_from_list = next(a for a in ap_list if a["approval_id"] == ev["approval_id"])

    for item_status, item_sec in [
        (h_from_list["status"], h_from_list["seconds_remaining"]),
        (h_one["status"], h_one["seconds_remaining"]),
        (tr_from_list["hold_status"], tr_from_list["seconds_remaining"]),
        (tr_one["hold_status"], tr_one["seconds_remaining"]),
        (ap_from_list["hold_status"], ap_from_list["seconds_remaining"]),
        (ap_one["hold_status"], ap_one["seconds_remaining"]),
    ]:
        assert item_status == "READY_TO_EXECUTE"
        assert item_sec == 0

    # Zero DB writes occurred on reads/auth: HoldQueue DB row is still HELD until write path
    db = SessionLocal()
    try:
        db_hold = db.query(HoldQueue).filter(HoldQueue.hold_id == hold_id).one()
        assert db_hold.status == "HELD"
        assert db.query(AuditLog).count() == audit_count_before
    finally:
        db.close()


def test_stats_window_buckets_and_cors_config(client, admin_headers):
    agent_id = _new_agent(client, admin_headers, "stats-win")
    client.post(
        "/v1/actions/evaluate",
        headers=admin_headers,
        json={"agent_id": agent_id, "action_name": "get_order", "payload": {"order_id": "O1"}},
    )
    client.post(
        "/v1/actions/evaluate",
        headers=admin_headers,
        json={"agent_id": agent_id, "action_name": "drop_table", "payload": {}},
    )

    s_1h = client.get(f"/v1/stats?agent_id={agent_id}&window=1h", headers=admin_headers)
    assert s_1h.status_code == 200
    b_1h = s_1h.json()
    assert b_1h["window"] == "1h"
    assert len(b_1h["buckets"]) == 12
    assert sum(b["total"] for b in b_1h["buckets"]) == 2
    assert b_1h["buckets"][-1]["ALLOW"] >= 1

    s_24h = client.get(f"/v1/stats?agent_id={agent_id}&window=24h", headers=admin_headers)
    assert s_24h.status_code == 200
    b_24h = s_24h.json()
    assert b_24h["window"] == "24h"
    assert len(b_24h["buckets"]) == 24
    assert sum(b["total"] for b in b_24h["buckets"]) == 2

    # Invalid window returns 422
    assert client.get("/v1/stats?window=7d", headers=admin_headers).status_code == 422

    # CORS strips wildcards and exposes headers
    assert parse_allowed_origins("*, https://app.example.com/, http://127.0.0.1:5173") == [
        "https://app.example.com",
        "http://127.0.0.1:5173",
    ]
    cors_res = client.options(
        "/v1/traces",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "GET",
            "Access-Control-Request-Headers": "X-API-Key",
        },
    )
    assert cors_res.status_code == 200
    assert cors_res.headers.get("access-control-allow-origin") == "http://localhost:5173"

    get_cors = client.get(
        f"/v1/traces?agent_id={agent_id}&limit=1",
        headers={**admin_headers, "Origin": "http://localhost:5173"},
    )
    assert get_cors.status_code == 200
    exposed = get_cors.headers.get("access-control-expose-headers", "").lower()
    assert "x-next-cursor" in exposed
    assert "x-process-time-ms" in exposed
