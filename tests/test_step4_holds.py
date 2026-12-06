from datetime import datetime, timedelta, timezone
import time
import uuid

from backend.app.database import SessionLocal, ensure_utc, utc_now
from backend.app.models import AuditLog, HoldQueue


def _new_agent(client, admin_headers, prefix="hold-agent"):
    agent_id = f"{prefix}-{uuid.uuid4().hex[:6]}"
    res = client.post(
        "/v1/agents",
        headers=admin_headers,
        json={"agent_id": agent_id, "name": f"Agent {agent_id}"},
    )
    assert res.status_code == 201
    return agent_id


def test_utc_timezone_normalization():
    naive_utc = datetime(2026, 12, 5, 11, 0, 0)
    normalized_naive = ensure_utc(naive_utc)
    assert normalized_naive.tzinfo == timezone.utc
    assert normalized_naive.hour == 11

    ist_dt = datetime(2026, 12, 5, 16, 30, 0, tzinfo=timezone(timedelta(hours=5, minutes=30)))
    normalized_ist = ensure_utc(ist_dt)
    assert normalized_ist.tzinfo == timezone.utc
    assert normalized_ist == datetime(2026, 12, 5, 11, 0, 0, tzinfo=timezone.utc)
    assert ensure_utc(None) is None


def test_approve_and_reject_compensatable_action(client, admin_headers):
    agent_id = _new_agent(client, admin_headers, "comp-apr")

    # Evaluate PAUSE (issue_refund amount 6000)
    eval_ok = client.post(
        "/v1/actions/evaluate",
        headers=admin_headers,
        json={
            "agent_id": agent_id,
            "action_name": "issue_refund",
            "payload": {"order_id": "ORD-1", "amount": 6000},
        },
    )
    assert eval_ok.status_code == 200
    trace_ok = eval_ok.json()["trace_id"]
    apr_ok = eval_ok.json()["approval_id"]

    # Approve -> execution_status becomes APPROVED, no hold created
    decide_ok = client.post(
        f"/v1/approvals/{apr_ok}/decide",
        headers=admin_headers,
        json={"decision": "APPROVE", "reviewer_note": "Verified order"},
    )
    assert decide_ok.status_code == 200
    body_ok = decide_ok.json()
    assert body_ok["status"] == "APPROVED"
    assert body_ok["hold_id"] is None
    assert body_ok["execution_status"] == "APPROVED"

    # Trace reflects APPROVED
    trace_res = client.get(f"/v1/traces/{trace_ok}", headers=admin_headers)
    assert trace_res.status_code == 200
    assert trace_res.json()["execution_status"] == "APPROVED"

    # Repeated APPROVE is idempotent (no duplicate audit log)
    repeat_ok = client.post(
        f"/v1/approvals/{apr_ok}/decide",
        headers=admin_headers,
        json={"decision": "APPROVE", "reviewer_note": "Repeat"},
    )
    assert repeat_ok.status_code == 200
    assert repeat_ok.json()["status"] == "APPROVED"

    # Conflicting REJECT after APPROVE -> 409
    conflict_reject = client.post(
        f"/v1/approvals/{apr_ok}/decide",
        headers=admin_headers,
        json={"decision": "REJECT", "reviewer_note": "Too late"},
    )
    assert conflict_reject.status_code == 409

    # Reject another PAUSE action -> CANCELLED, no hold
    eval_rej = client.post(
        "/v1/actions/evaluate",
        headers=admin_headers,
        json={
            "agent_id": agent_id,
            "action_name": "issue_refund",
            "payload": {"order_id": "ORD-2", "amount": 7000},
        },
    )
    trace_rej = eval_rej.json()["trace_id"]
    apr_rej = eval_rej.json()["approval_id"]

    decide_rej = client.post(
        f"/v1/approvals/{apr_rej}/decide",
        headers=admin_headers,
        json={"decision": "REJECT", "reviewer_note": "Suspicious request"},
    )
    assert decide_rej.status_code == 200
    assert decide_rej.json()["status"] == "REJECTED"
    assert decide_rej.json()["execution_status"] == "CANCELLED"
    assert decide_rej.json()["hold_id"] is None

    # Conflicting APPROVE after REJECT -> 409
    conflict_apr = client.post(
        f"/v1/approvals/{apr_rej}/decide",
        headers=admin_headers,
        json={"decision": "APPROVE", "reviewer_note": "Changed mind"},
    )
    assert conflict_apr.status_code == 409

    db = SessionLocal()
    try:
        assert db.query(AuditLog).filter(AuditLog.trace_id == trace_ok, AuditLog.event_type == "APPROVAL_DECIDED").count() == 1
        assert db.query(AuditLog).filter(AuditLog.trace_id == trace_rej, AuditLog.event_type == "APPROVAL_DECIDED").count() == 1
        assert db.query(HoldQueue).filter(HoldQueue.trace_id == trace_ok).count() == 0
        assert db.query(HoldQueue).filter(HoldQueue.trace_id == trace_rej).count() == 0
    finally:
        db.close()


def test_irreversible_hold_expiry_cancel_and_release(client, admin_headers):
    agent_id = _new_agent(client, admin_headers, "irrev-hold")

    # Configure 1-second hold delay for expiry test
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

    # 1. Approve IRREVERSIBLE -> creates HELD row, trace.execution_status == HELD
    e1 = client.post(
        "/v1/actions/evaluate",
        headers=admin_headers,
        json={"agent_id": agent_id, "action_name": "send_email", "payload": {"to": "a@example.com"}},
    )
    assert e1.status_code == 200
    t1 = e1.json()["trace_id"]
    a1 = e1.json()["approval_id"]

    d1 = client.post(
        f"/v1/approvals/{a1}/decide",
        headers=admin_headers,
        json={"decision": "APPROVE", "reviewer_note": "OK to send"},
    )
    assert d1.status_code == 200
    d1_body = d1.json()
    assert d1_body["status"] == "APPROVED"
    assert d1_body["execution_status"] == "HELD"
    h1 = d1_body["hold_id"]
    assert h1 is not None

    # Verify repeated decide never creates a second hold
    d1_repeat = client.post(
        f"/v1/approvals/{a1}/decide",
        headers=admin_headers,
        json={"decision": "APPROVE", "reviewer_note": "Again"},
    )
    assert d1_repeat.status_code == 200
    assert d1_repeat.json()["hold_id"] == h1

    db = SessionLocal()
    try:
        assert db.query(HoldQueue).filter(HoldQueue.trace_id == t1).count() == 1
    finally:
        db.close()

    # Wait > 1 second for lazy expiry
    time.sleep(1.2)
    h1_polled = client.get(f"/v1/holds/{h1}", headers=admin_headers)
    assert h1_polled.status_code == 200
    assert h1_polled.json()["status"] == "READY_TO_EXECUTE"

    # Cancelling after expiry returns 409
    cancel_expired = client.post(f"/v1/holds/{h1}/cancel", headers=admin_headers)
    assert cancel_expired.status_code == 409

    # Releasing an already READY_TO_EXECUTE hold is idempotent
    release_idempotent = client.post(f"/v1/holds/{h1}/release", headers=admin_headers)
    assert release_idempotent.status_code == 200
    assert release_idempotent.json()["status"] == "READY_TO_EXECUTE"

    # 2. Switch to 60s hold delay to test cancel before expiry and manual release
    client.put(
        f"/v1/policies?agent_id={agent_id}",
        headers=admin_headers,
        json={
            "allow_threshold": 35,
            "block_threshold": 70,
            "velocity_limit_per_min": 60,
            "hold_delay_seconds": 60,
            "blocked_actions": ["drop_table"],
            "restricted_fields": [],
            "rules": [],
        },
    )

    # Cancel before expiry
    e2 = client.post(
        "/v1/actions/evaluate",
        headers=admin_headers,
        json={"agent_id": agent_id, "action_name": "send_email", "payload": {"to": "b@example.com"}},
    )
    t2 = e2.json()["trace_id"]
    a2 = e2.json()["approval_id"]
    h2 = client.post(
        f"/v1/approvals/{a2}/decide",
        headers=admin_headers,
        json={"decision": "APPROVE"},
    ).json()["hold_id"]

    c2 = client.post(f"/v1/holds/{h2}/cancel", headers=admin_headers)
    assert c2.status_code == 200
    assert c2.json()["status"] == "HELD_AND_CANCELLED"

    t2_detail = client.get(f"/v1/traces/{t2}", headers=admin_headers).json()
    assert t2_detail["execution_status"] == "CANCELLED"
    assert t2_detail["rollback_status"] == "HELD_AND_CANCELLED"

    # Releasing a cancelled hold returns 409
    assert client.post(f"/v1/holds/{h2}/release", headers=admin_headers).status_code == 409

    # Manual release before expiry
    e3 = client.post(
        "/v1/actions/evaluate",
        headers=admin_headers,
        json={"agent_id": agent_id, "action_name": "send_email", "payload": {"to": "c@example.com"}},
    )
    a3 = e3.json()["approval_id"]
    h3 = client.post(
        f"/v1/approvals/{a3}/decide",
        headers=admin_headers,
        json={"decision": "APPROVE"},
    ).json()["hold_id"]

    r3 = client.post(f"/v1/holds/{h3}/release", headers=admin_headers)
    assert r3.status_code == 200
    assert r3.json()["status"] == "READY_TO_EXECUTE"
    assert client.post(f"/v1/holds/{h3}/cancel", headers=admin_headers).status_code == 409

    db = SessionLocal()
    try:
        assert db.query(AuditLog).filter(AuditLog.trace_id == t2, AuditLog.event_type == "HOLD_CANCELLED").count() == 1
        assert db.query(AuditLog).filter(AuditLog.trace_id == e3.json()["trace_id"], AuditLog.event_type == "HOLD_RELEASED").count() == 1
    finally:
        db.close()


def test_agent_key_permissions_and_404_isolation(client, admin_headers):
    agent_a = _new_agent(client, admin_headers, "iso-a")
    agent_b = _new_agent(client, admin_headers, "iso-b")

    key_a_res = client.post(
        "/v1/keys",
        headers=admin_headers,
        json={"name": "Agent A Key", "role": "agent", "bound_agent_id": agent_a},
    )
    assert key_a_res.status_code == 201
    headers_a = {"X-API-Key": key_a_res.json()["raw_key"]}

    # Create paused actions for both agents
    eval_a = client.post(
        "/v1/actions/evaluate",
        headers=headers_a,
        json={"agent_id": agent_a, "action_name": "send_email", "payload": {"to": "a@x.com"}},
    )
    apr_a = eval_a.json()["approval_id"]

    eval_b = client.post(
        "/v1/actions/evaluate",
        headers=admin_headers,
        json={"agent_id": agent_b, "action_name": "send_email", "payload": {"to": "b@x.com"}},
    )
    apr_b = eval_b.json()["approval_id"]

    # Agent A can poll its own approval, cannot see agent B's approval (404)
    assert client.get(f"/v1/approvals/{apr_a}", headers=headers_a).status_code == 200
    assert client.get(f"/v1/approvals/{apr_b}", headers=headers_a).status_code == 404
    assert client.get(f"/v1/approvals?agent_id={agent_b}", headers=headers_a).status_code == 404

    list_a = client.get("/v1/approvals", headers=headers_a)
    assert list_a.status_code == 200
    assert all(item["agent_id"] == agent_a for item in list_a.json())

    # Agent key cannot decide
    assert (
        client.post(
            f"/v1/approvals/{apr_a}/decide",
            headers=headers_a,
            json={"decision": "APPROVE"},
        ).status_code
        == 403
    )

    # Admin approves both -> holds created
    hold_a = client.post(
        f"/v1/approvals/{apr_a}/decide",
        headers=admin_headers,
        json={"decision": "APPROVE"},
    ).json()["hold_id"]
    hold_b = client.post(
        f"/v1/approvals/{apr_b}/decide",
        headers=admin_headers,
        json={"decision": "APPROVE"},
    ).json()["hold_id"]

    # Agent A can poll its own hold, gets 404 on agent B's hold, gets 403 on cancel/release
    assert client.get(f"/v1/holds/{hold_a}", headers=headers_a).status_code == 200
    assert client.get(f"/v1/holds/{hold_b}", headers=headers_a).status_code == 404
    assert client.get(f"/v1/holds?agent_id={agent_b}", headers=headers_a).status_code == 404
    assert client.post(f"/v1/holds/{hold_a}/cancel", headers=headers_a).status_code == 403
    assert client.post(f"/v1/holds/{hold_a}/release", headers=headers_a).status_code == 403
