import uuid

from backend.app.database import SessionLocal
from backend.app.models import AuditLog, HoldQueue


def _new_agent(client, admin_headers, prefix="rb-agent"):
    agent_id = f"{prefix}-{uuid.uuid4().hex[:6]}"
    res = client.post(
        "/v1/agents",
        headers=admin_headers,
        json={"agent_id": agent_id, "name": f"Agent {agent_id}"},
    )
    assert res.status_code == 201
    return agent_id


def test_complete_eligibility_and_idempotency(client, admin_headers):
    agent_id = _new_agent(client, admin_headers, "comp-elig")

    # 1. PAUSEd unapproved action cannot be completed (even though execution_status is PENDING)
    pause_eval = client.post(
        "/v1/actions/evaluate",
        headers=admin_headers,
        json={
            "agent_id": agent_id,
            "action_name": "issue_refund",
            "payload": {"order_id": "O1", "amount": 6000},
            "before_state": {"refunded": 0},
        },
    ).json()
    assert client.post(
        f"/v1/actions/{pause_eval['trace_id']}/complete",
        headers=admin_headers,
        json={"status": "SUCCESS"},
    ).status_code == 409

    # Reject it -> still cannot complete
    client.post(
        f"/v1/approvals/{pause_eval['approval_id']}/decide",
        headers=admin_headers,
        json={"decision": "REJECT"},
    )
    assert client.post(
        f"/v1/actions/{pause_eval['trace_id']}/complete",
        headers=admin_headers,
        json={"status": "SUCCESS"},
    ).status_code == 409

    # 2. BLOCKed action cannot be completed
    blk_eval = client.post(
        "/v1/actions/evaluate",
        headers=admin_headers,
        json={"agent_id": agent_id, "action_name": "drop_table", "payload": {}},
    ).json()
    assert client.post(
        f"/v1/actions/{blk_eval['trace_id']}/complete",
        headers=admin_headers,
        json={"status": "SUCCESS"},
    ).status_code == 409

    # 3. ALLOW action can complete, is idempotent, and rejects conflicting status
    allow_eval = client.post(
        "/v1/actions/evaluate",
        headers=admin_headers,
        json={
            "agent_id": agent_id,
            "action_name": "update_stock",
            "payload": {"sku": "SKU-1", "delta": -2},
            "before_state": {"sku": "SKU-1", "qty": 10},
        },
    ).json()
    comp_ok = client.post(
        f"/v1/actions/{allow_eval['trace_id']}/complete",
        headers=admin_headers,
        json={"status": "SUCCESS", "after_state": {"sku": "SKU-1", "qty": 8}},
    )
    assert comp_ok.status_code == 200
    assert comp_ok.json()["execution_status"] == "SUCCESS"
    assert comp_ok.json()["rollback_status"] == "READY"
    assert comp_ok.json()["after_state"] == {"sku": "SKU-1", "qty": 8}

    # Idempotent repeat
    comp_repeat = client.post(
        f"/v1/actions/{allow_eval['trace_id']}/complete",
        headers=admin_headers,
        json={"status": "SUCCESS"},
    )
    assert comp_repeat.status_code == 200
    assert comp_repeat.json()["execution_status"] == "SUCCESS"

    # Conflicting status -> 409
    assert client.post(
        f"/v1/actions/{allow_eval['trace_id']}/complete",
        headers=admin_headers,
        json={"status": "FAILED"},
    ).status_code == 409

    # 4. IRREVERSIBLE action: refused while HELD, allowed after manual release -> hold becomes EXECUTED
    irrev_eval = client.post(
        "/v1/actions/evaluate",
        headers=admin_headers,
        json={"agent_id": agent_id, "action_name": "send_email", "payload": {"to": "x@y.com"}},
    ).json()
    hold_id = client.post(
        f"/v1/approvals/{irrev_eval['approval_id']}/decide",
        headers=admin_headers,
        json={"decision": "APPROVE"},
    ).json()["hold_id"]

    # Refused while still HELD
    assert client.post(
        f"/v1/actions/{irrev_eval['trace_id']}/complete",
        headers=admin_headers,
        json={"status": "SUCCESS"},
    ).status_code == 409

    # Release and complete
    client.post(f"/v1/holds/{hold_id}/release", headers=admin_headers)
    irrev_comp = client.post(
        f"/v1/actions/{irrev_eval['trace_id']}/complete",
        headers=admin_headers,
        json={"status": "SUCCESS", "after_state": {"sent": True}},
    )
    assert irrev_comp.status_code == 200
    assert irrev_comp.json()["hold_status"] == "EXECUTED"

    db = SessionLocal()
    try:
        hold = db.query(HoldQueue).filter(HoldQueue.hold_id == hold_id).first()
        assert hold.status == "EXECUTED"
    finally:
        db.close()


def test_single_action_rollback_all_classes_and_confirm(client, admin_headers):
    agent_id = _new_agent(client, admin_headers, "rb-classes")

    # 1. REVERSIBLE -> returns before_state, idempotent, confirmable
    rev = client.post(
        "/v1/actions/evaluate",
        headers=admin_headers,
        json={
            "agent_id": agent_id,
            "action_name": "update_stock",
            "payload": {"sku": "A", "delta": -1},
            "before_state": {"qty": 20},
        },
    ).json()
    client.post(
        f"/v1/actions/{rev['trace_id']}/complete",
        headers=admin_headers,
        json={"status": "SUCCESS", "after_state": {"qty": 19}},
    )
    rb_rev = client.post(f"/v1/actions/{rev['trace_id']}/rollback", headers=admin_headers)
    assert rb_rev.status_code == 200
    assert rb_rev.json()["rollback_status"] == "ROLLED_BACK"
    assert rb_rev.json()["before_state"] == {"qty": 20}

    # Repeat is idempotent & only 1 audit log
    rb_rev2 = client.post(f"/v1/actions/{rev['trace_id']}/rollback", headers=admin_headers)
    assert rb_rev2.status_code == 200
    assert rb_rev2.json()["already_processed"] is True

    # Confirm rollback (idempotent)
    conf1 = client.post(f"/v1/actions/{rev['trace_id']}/rollback/confirm", headers=admin_headers)
    assert conf1.status_code == 200
    assert conf1.json()["rollback_confirmed_at"] is not None
    conf2 = client.post(f"/v1/actions/{rev['trace_id']}/rollback/confirm", headers=admin_headers)
    assert conf2.status_code == 200
    assert conf2.json()["rollback_confirmed_at"] == conf1.json()["rollback_confirmed_at"]

    # 1b. REVERSIBLE FAILED step -> returns before_state to restore (not uncertain)
    rev_fail = client.post(
        "/v1/actions/evaluate",
        headers=admin_headers,
        json={
            "agent_id": agent_id,
            "action_name": "update_stock",
            "payload": {"sku": "A-FAIL", "delta": -1},
            "before_state": {"qty": 30},
        },
    ).json()
    client.post(f"/v1/actions/{rev_fail['trace_id']}/complete", headers=admin_headers, json={"status": "FAILED"})
    rb_rev_fail = client.post(f"/v1/actions/{rev_fail['trace_id']}/rollback", headers=admin_headers)
    assert rb_rev_fail.status_code == 200
    assert rb_rev_fail.json()["rollback_status"] == "ROLLED_BACK"
    assert rb_rev_fail.json()["effect_uncertain"] is False
    assert rb_rev_fail.json()["before_state"] == {"qty": 30}

    # 2. COMPENSATABLE -> returns compensating_action + compensating_payload
    comp = client.post(
        "/v1/actions/evaluate",
        headers=admin_headers,
        json={
            "agent_id": agent_id,
            "action_name": "issue_refund",
            "payload": {"order_id": "ORD-9", "amount": 2000},
            "before_state": {"refunded": 0},
        },
    ).json()
    client.post(
        f"/v1/actions/{comp['trace_id']}/complete",
        headers=admin_headers,
        json={"status": "SUCCESS", "after_state": {"refunded": 2000}},
    )
    rb_comp = client.post(f"/v1/actions/{comp['trace_id']}/rollback", headers=admin_headers)
    assert rb_comp.status_code == 200
    assert rb_comp.json()["rollback_status"] == "COMPENSATED"
    assert rb_comp.json()["compensating_action"] == "reverse_refund"
    assert rb_comp.json()["compensating_payload"] == {
        "original_payload": {"order_id": "ORD-9", "amount": 2000},
        "before_state": {"refunded": 0},
        "after_state": {"refunded": 2000},
    }

    # 3. COMPENSATABLE with no compensating_action in registry -> FAILED + 409
    no_comp_action = f"comp_missing_{uuid.uuid4().hex[:5]}"
    # Insert directly via SQLAlchemy or test missing entry by registering REVERSIBLE then changing?
    # Registry enforces compensating_action on POST, so an unregistered or cleared entry tests missing mapping:
    # We'll test via DB update to simulate an incomplete registry entry.
    client.post(
        "/v1/action-registry",
        headers=admin_headers,
        json={
            "action_name": no_comp_action,
            "action_class": "COMPENSATABLE",
            "compensating_action": "temp_comp",
        },
    )
    from backend.app.models import ActionRegistry

    db = SessionLocal()
    try:
        entry = db.query(ActionRegistry).filter(ActionRegistry.action_name == no_comp_action).first()
        entry.compensating_action = None
        db.commit()
    finally:
        db.close()

    missing_tr = client.post(
        "/v1/actions/evaluate",
        headers=admin_headers,
        json={"agent_id": agent_id, "action_name": no_comp_action, "payload": {"id": 1}},
    ).json()
    client.post(
        f"/v1/actions/{missing_tr['trace_id']}/complete",
        headers=admin_headers,
        json={"status": "SUCCESS"},
    )
    rb_missing = client.post(f"/v1/actions/{missing_tr['trace_id']}/rollback", headers=admin_headers)
    assert rb_missing.status_code == 409
    assert client.get(f"/v1/traces/{missing_tr['trace_id']}", headers=admin_headers).json()["rollback_status"] == "FAILED"

    # 4. IRREVERSIBLE cancelled while HELD -> HELD_AND_CANCELLED
    irrev_held = client.post(
        "/v1/actions/evaluate",
        headers=admin_headers,
        json={"agent_id": agent_id, "action_name": "send_email", "payload": {"to": "h@x.com"}},
    ).json()
    client.post(
        f"/v1/approvals/{irrev_held['approval_id']}/decide",
        headers=admin_headers,
        json={"decision": "APPROVE"},
    )
    rb_held = client.post(f"/v1/actions/{irrev_held['trace_id']}/rollback", headers=admin_headers)
    assert rb_held.status_code == 200
    assert rb_held.json()["rollback_status"] == "HELD_AND_CANCELLED"

    # 5. IRREVERSIBLE after execution -> IRREVERSIBLE_BLOCKED
    irrev_done = client.post(
        "/v1/actions/evaluate",
        headers=admin_headers,
        json={"agent_id": agent_id, "action_name": "send_email", "payload": {"to": "d@x.com"}},
    ).json()
    h_done = client.post(
        f"/v1/approvals/{irrev_done['approval_id']}/decide",
        headers=admin_headers,
        json={"decision": "APPROVE"},
    ).json()["hold_id"]
    client.post(f"/v1/holds/{h_done}/release", headers=admin_headers)
    client.post(f"/v1/actions/{irrev_done['trace_id']}/complete", headers=admin_headers, json={"status": "SUCCESS"})
    rb_done = client.post(f"/v1/actions/{irrev_done['trace_id']}/rollback", headers=admin_headers)
    assert rb_done.status_code == 200
    assert rb_done.json()["rollback_status"] == "IRREVERSIBLE_BLOCKED"
    assert "cannot roll back" in rb_done.json()["message"].lower()

    db = SessionLocal()
    try:
        assert db.query(AuditLog).filter(AuditLog.trace_id == rev["trace_id"], AuditLog.event_type == "ROLLBACK").count() == 1
        assert db.query(AuditLog).filter(AuditLog.trace_id == rev["trace_id"], AuditLog.event_type == "ROLLBACK_CONFIRMED").count() == 1
    finally:
        db.close()


def test_chain_rollback_reverse_order_failed_step_and_blocked_skip(client, admin_headers):
    agent_id = _new_agent(client, admin_headers, "chain-agent")
    chain_id = f"chain-{uuid.uuid4().hex[:6]}"

    # Step 0: get_order (REVERSIBLE, SUCCESS)
    s0 = client.post(
        "/v1/actions/evaluate",
        headers=admin_headers,
        json={
            "agent_id": agent_id,
            "action_name": "get_order",
            "payload": {"order_id": "ORD-10"},
            "before_state": {"checked": False},
            "chain_id": chain_id,
            "step_index": 0,
        },
    ).json()
    client.post(f"/v1/actions/{s0['trace_id']}/complete", headers=admin_headers, json={"status": "SUCCESS"})

    # Step 1: update_stock (REVERSIBLE, SUCCESS)
    s1 = client.post(
        "/v1/actions/evaluate",
        headers=admin_headers,
        json={
            "agent_id": agent_id,
            "action_name": "update_stock",
            "payload": {"sku": "SKU-9", "delta": -1},
            "before_state": {"qty": 50},
            "chain_id": chain_id,
            "step_index": 1,
        },
    ).json()
    client.post(
        f"/v1/actions/{s1['trace_id']}/complete",
        headers=admin_headers,
        json={"status": "SUCCESS", "after_state": {"qty": 49}},
    )

    # Step 2: issue_refund (COMPENSATABLE, FAILS) -> rollback_status must be NONE until rollback is requested
    s2 = client.post(
        "/v1/actions/evaluate",
        headers=admin_headers,
        json={
            "agent_id": agent_id,
            "action_name": "issue_refund",
            "payload": {"order_id": "ORD-10", "amount": 1500},
            "before_state": {"refunded": 0},
            "chain_id": chain_id,
            "step_index": 2,
        },
    ).json()
    s2_comp = client.post(
        f"/v1/actions/{s2['trace_id']}/complete",
        headers=admin_headers,
        json={"status": "FAILED"},
    )
    assert s2_comp.status_code == 200
    assert s2_comp.json()["rollback_status"] == "NONE"

    # Inspect GET /v1/chains/{chain_id}
    chain_get = client.get(f"/v1/chains/{chain_id}", headers=admin_headers)
    assert chain_get.status_code == 200
    assert [s["step_index"] for s in chain_get.json()["steps"]] == [0, 1, 2]

    # Roll back chain -> reverse order [2, 1, 0]
    rb_chain = client.post(f"/v1/chains/{chain_id}/rollback", headers=admin_headers)
    assert rb_chain.status_code == 200
    results = rb_chain.json()["results"]
    assert [r["step_index"] for r in results] == [2, 1, 0]
    assert results[0]["outcome"] == "FAILED_STEP_HINT"
    assert results[0]["rollback_status"] == "FAILED"
    assert results[0]["effect_uncertain"] is True
    assert results[0]["before_state"] == {"refunded": 0}
    assert results[1]["rollback_status"] == "ROLLED_BACK"
    assert results[1]["before_state"] == {"qty": 50}
    assert results[2]["rollback_status"] == "ROLLED_BACK"

    # Repeat chain rollback returns same per-step results with already_processed=True
    rb_chain2 = client.post(f"/v1/chains/{chain_id}/rollback", headers=admin_headers)
    assert rb_chain2.status_code == 200
    results2 = rb_chain2.json()["results"]
    assert [r["step_index"] for r in results2] == [2, 1, 0]
    assert all(r["already_processed"] is True for r in results2)

    # Second chain: includes a BLOCKED step and an executed IRREVERSIBLE step -> continues past both
    chain2 = f"chain-blk-{uuid.uuid4().hex[:6]}"
    c0 = client.post(
        "/v1/actions/evaluate",
        headers=admin_headers,
        json={
            "agent_id": agent_id,
            "action_name": "update_stock",
            "payload": {"sku": "X", "delta": -1},
            "before_state": {"qty": 5},
            "chain_id": chain2,
            "step_index": 0,
        },
    ).json()
    client.post(f"/v1/actions/{c0['trace_id']}/complete", headers=admin_headers, json={"status": "SUCCESS"})

    c1 = client.post(
        "/v1/actions/evaluate",
        headers=admin_headers,
        json={
            "agent_id": agent_id,
            "action_name": "send_email",
            "payload": {"to": "z@x.com"},
            "chain_id": chain2,
            "step_index": 1,
        },
    ).json()
    h1 = client.post(
        f"/v1/approvals/{c1['approval_id']}/decide",
        headers=admin_headers,
        json={"decision": "APPROVE"},
    ).json()["hold_id"]
    client.post(f"/v1/holds/{h1}/release", headers=admin_headers)
    client.post(f"/v1/actions/{c1['trace_id']}/complete", headers=admin_headers, json={"status": "SUCCESS"})

    # Blocked step 2
    client.post(
        "/v1/actions/evaluate",
        headers=admin_headers,
        json={
            "agent_id": agent_id,
            "action_name": "drop_table",
            "payload": {},
            "chain_id": chain2,
            "step_index": 2,
        },
    )

    rb2 = client.post(f"/v1/chains/{chain2}/rollback", headers=admin_headers).json()["results"]
    assert [r["step_index"] for r in rb2] == [2, 1, 0]
    assert rb2[0]["outcome"] == "SKIPPED"
    assert rb2[1]["rollback_status"] == "IRREVERSIBLE_BLOCKED"
    assert rb2[2]["rollback_status"] == "ROLLED_BACK"
    assert rb2[2]["before_state"] == {"qty": 5}


def test_agent_key_rollback_isolation_and_stats(client, admin_headers):
    agent_a = _new_agent(client, admin_headers, "iso-rb-a")
    agent_b = _new_agent(client, admin_headers, "iso-rb-b")
    key_a = client.post(
        "/v1/keys",
        headers=admin_headers,
        json={"name": "RB Key A", "role": "agent", "bound_agent_id": agent_a},
    ).json()["raw_key"]
    headers_a = {"X-API-Key": key_a}

    shared_chain = f"shared-{uuid.uuid4().hex[:6]}"
    ta = client.post(
        "/v1/actions/evaluate",
        headers=headers_a,
        json={
            "agent_id": agent_a,
            "action_name": "update_stock",
            "payload": {"sku": "S1"},
            "before_state": {"qty": 10},
            "chain_id": shared_chain,
            "step_index": 0,
        },
    ).json()["trace_id"]
    client.post(f"/v1/actions/{ta}/complete", headers=headers_a, json={"status": "SUCCESS"})

    tb = client.post(
        "/v1/actions/evaluate",
        headers=admin_headers,
        json={
            "agent_id": agent_b,
            "action_name": "update_stock",
            "payload": {"sku": "S2"},
            "before_state": {"qty": 20},
            "chain_id": shared_chain,
            "step_index": 1,
        },
    ).json()["trace_id"]
    client.post(f"/v1/actions/{tb}/complete", headers=admin_headers, json={"status": "SUCCESS"})

    # Agent A cannot complete, rollback, or confirm Agent B's trace (404)
    assert client.post(f"/v1/actions/{tb}/rollback", headers=headers_a).status_code == 404
    assert client.post(f"/v1/actions/{tb}/rollback/confirm", headers=headers_a).status_code == 404

    # Agent A sees & rolls back only its own step in shared_chain; Admin sees both
    chain_a = client.get(f"/v1/chains/{shared_chain}", headers=headers_a).json()["steps"]
    assert [s["trace_id"] for s in chain_a] == [ta]
    chain_admin = client.get(f"/v1/chains/{shared_chain}", headers=admin_headers).json()["steps"]
    assert [s["trace_id"] for s in chain_admin] == [ta, tb]

    rb_a = client.post(f"/v1/chains/{shared_chain}/rollback", headers=headers_a).json()["results"]
    assert [r["trace_id"] for r in rb_a] == [ta]
    assert client.get(f"/v1/traces/{tb}", headers=admin_headers).json()["rollback_status"] == "READY"

    # Stats endpoint: excludes eval traces by default, includes when requested
    eval_tr = client.post(
        "/v1/actions/evaluate",
        headers=admin_headers,
        json={"agent_id": agent_a, "action_name": "send_email", "payload": {}, "eval_mode": True},
    )
    assert eval_tr.status_code == 200

    stats_a = client.get("/v1/stats", headers=headers_a).json()
    assert stats_a["total_traces"] == 1
    assert stats_a["counts_by_decision"]["ALLOW"] == 1
    assert stats_a["counts_per_agent"] == {agent_a: 1}

    stats_a_eval = client.get(f"/v1/stats?agent_id={agent_a}&include_eval=true", headers=admin_headers).json()
    assert stats_a_eval["total_traces"] == 2
    assert client.get(f"/v1/stats?agent_id={agent_b}", headers=headers_a).status_code == 404
