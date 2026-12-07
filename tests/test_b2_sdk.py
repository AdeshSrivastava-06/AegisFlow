import ast
import asyncio
import hashlib
import json
from pathlib import Path
import sys
import uuid

import httpx
import pytest

# Import SDK directly from ./sdk with zero backend dependencies inside the SDK itself
SDK_DIR = Path(__file__).resolve().parents[1] / "sdk"
if str(SDK_DIR) not in sys.path:
    sys.path.insert(0, str(SDK_DIR))

from aegisflow_sdk import (  # noqa: E402
    ActionBlocked,
    ActionCancelled,
    ActionRejected,
    AegisConfig,
    AegisFlowClient,
    ApprovalPending,
    ApprovalTimeout,
    AsyncAegisFlowClient,
    GatewayUnavailable,
    ToolHook,
    guard,
    wrap_tools,
)


def _new_agent_with_key(client, admin_headers, prefix="sdk-ag"):
    agent_id = f"{prefix}-{uuid.uuid4().hex[:6]}"
    assert (
        client.post(
            "/v1/agents",
            headers=admin_headers,
            json={"agent_id": agent_id, "name": f"Agent {agent_id}"},
        ).status_code
        == 201
    )
    key_res = client.post(
        "/v1/keys",
        headers=admin_headers,
        json={"name": f"Key {agent_id}", "role": "agent", "bound_agent_id": agent_id},
    )
    assert key_res.status_code == 201
    return agent_id, key_res.json()["raw_key"]


def _store_hash(store: dict) -> str:
    return hashlib.sha256(json.dumps(store, sort_keys=True).encode("utf-8")).hexdigest()


def test_sdk_has_no_backend_imports():
    sdk_root = Path(__file__).resolve().parents[1] / "sdk" / "aegisflow_sdk"
    for py_file in sdk_root.glob("*.py"):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    assert alias.name != "backend" and not alias.name.startswith("backend."), (
                        f"Forbidden import of '{alias.name}' in {py_file}"
                    )
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                assert mod != "backend" and not mod.startswith("backend."), (
                    f"Forbidden from-import of '{mod}' in {py_file}"
                )
    pyproject = (sdk_root.parent / "pyproject.toml").read_text(encoding="utf-8")
    assert '"httpx' in pyproject


def test_style_1_function_calling_loop_allow_block_and_chain_rollback(client, admin_headers):
    """Agent style 1: plain function-calling loop with dict-wrapped tools and store rollback."""
    agent_id, agent_key = _new_agent_with_key(client, admin_headers, "loop-ag")
    store = {"orders": {"ORD-1": {"status": "open", "refunded": 0}}, "stock": {"SKU-1": 10}}
    initial_hash = _store_hash(store)

    seen_headers = []
    orig_request = client.request

    def spying_request(method, url, **kwargs):
        seen_headers.append(kwargs.get("headers") or {})
        return orig_request(method, url, **kwargs)

    # Lightweight wrapper on existing TestClient to verify X-Client header without patching internals
    class HeaderSpyClient:
        def request(self, method, url, **kwargs):
            return spying_request(method, url, **kwargs)

    sdk = AegisFlowClient(
        http_client=HeaderSpyClient(),  # type: ignore[arg-type]
        api_key=agent_key,
        agent_id=agent_id,
    )

    def get_order(order_id: str) -> dict:
        return dict(store["orders"][order_id])

    def update_stock(sku: str, delta: int) -> dict:
        store["stock"][sku] += delta
        if store["stock"][sku] < 0:
            raise RuntimeError("Insufficient stock")
        return {"sku": sku, "qty": store["stock"][sku]}

    def issue_refund(order_id: str, amount: int) -> dict:
        if amount == 2222:
            raise RuntimeError("Payment processor error")
        store["orders"][order_id]["refunded"] += amount
        return dict(store["orders"][order_id])

    tools = wrap_tools(
        {"get_order": get_order, "update_stock": update_stock, "issue_refund": issue_refund},
        client=sdk,
        hooks={
            "update_stock": ToolHook(
                state_getter=lambda sku, delta: {"sku": sku, "qty": store["stock"][sku]},
                restore_fn=lambda step: store["stock"].__setitem__(
                    step["before_state"]["sku"], step["before_state"]["qty"]
                ),
            ),
            "issue_refund": ToolHook(
                state_getter=lambda order_id, amount: dict(store["orders"][order_id]),
                verify_fn=lambda step: False,  # verify payment processor did not apply refund
            ),
        },
    )

    # Simulated LLM function-calling loop: step 0 ALLOW, step 1 ALLOW, step 2 raises FAILED
    calls = [
        ("get_order", {"order_id": "ORD-1"}),
        ("update_stock", {"sku": "SKU-1", "delta": -3}),
        ("issue_refund", {"order_id": "ORD-1", "amount": 2222}),
    ]
    with sdk.chain() as ch:
        with pytest.raises(RuntimeError, match="Payment processor error"):
            for name, kwargs in calls:
                tools[name](**kwargs)

    assert any(h.get("X-Client", "").startswith("aegisflow-sdk/") for h in seen_headers)
    assert store["stock"]["SKU-1"] == 7

    # Rollback chain in reverse order + confirm restored steps
    reports = sdk.rollback_chain(ch.chain_id)
    assert [r.action_name for r in reports] == ["issue_refund", "update_stock", "get_order"]
    assert reports[0].sdk_status == "verified_not_applied"
    assert reports[1].sdk_status == "restored" and reports[1].confirmed is True
    assert _store_hash(store) == initial_hash

    # Blocked call raises ActionBlocked carrying decided_by & triggered_rules
    blocked_tools = wrap_tools({"drop_table": lambda table: "dropped"}, client=sdk)
    with pytest.raises(ActionBlocked) as exc_info:
        blocked_tools["drop_table"](table="orders")
    assert exc_info.value.decided_by == "rule:blocked_actions"
    assert len(exc_info.value.triggered_rules) >= 1


def test_style_2_tool_owning_class_and_pause_outcomes(client, admin_headers):
    """Agent style 2: class owning its tools with @guard, PAUSE wait/raise/reject/cancel."""
    agent_id, agent_key = _new_agent_with_key(client, admin_headers, "class-ag")

    # Configure short hold delay (1s) for wait/cancel tests
    client.put(
        f"/v1/policies?agent_id={agent_id}",
        headers=admin_headers,
        json={
            "allow_threshold": 35,
            "block_threshold": 70,
            "velocity_limit_per_min": 60,
            "hold_delay_seconds": 1,
            "blocked_actions": ["drop_table"],
            "restricted_fields": ["password"],
            "rules": [
                {
                    "name": "high_refund_approval",
                    "action_name": "issue_refund",
                    "field": "amount",
                    "operator": "gt",
                    "value": 5000,
                    "effect": "PAUSE",
                    "score": 45,
                }
            ],
        },
    )

    class SupportAgent:
        def __init__(self, sdk_client: AegisFlowClient) -> None:
            self.sdk = sdk_client
            self.sent: list[str] = []
            self.refunds: list[int] = []

            self.issue_refund = sdk_client.guard(action="issue_refund")(self._issue_refund)
            self.send_email = sdk_client.guard(action="send_email")(self._send_email)

        def _issue_refund(self, order_id: str, amount: int) -> str:
            self.refunds.append(amount)
            return f"refunded {amount} for {order_id}"

        def _send_email(self, to: str, subject: str) -> str:
            self.sent.append(to)
            return f"sent to {to}"

    # 1. pause_mode="raise" -> raises ApprovalPending immediately, tool does not run
    sdk_raise = AegisFlowClient(
        http_client=client,
        api_key=agent_key,
        agent_id=agent_id,
        pause_mode="raise",
    )
    ag_raise = SupportAgent(sdk_raise)
    with pytest.raises(ApprovalPending) as pend:
        ag_raise.issue_refund("ORD-10", 7000)
    assert pend.value.approval_id is not None
    assert ag_raise.refunds == []

    # Reject that approval -> pause_mode="wait" on a new call rejects via ActionRejected
    sdk_wait = AegisFlowClient(
        http_client=client,
        api_key=agent_key,
        agent_id=agent_id,
        pause_mode="wait",
        pause_timeout=5.0,
        poll_interval=0.05,
    )
    # Create an approval directly & reject it while polling? Here pre-decide isn't possible before evaluate,
    # so test pause_mode="wait" timeout + background-like rejection cleanly via a minimal proxy wrapper!
    with pytest.raises(ApprovalTimeout):
        sdk_timeout = AegisFlowClient(
            http_client=client,
            api_key=agent_key,
            agent_id=agent_id,
            pause_mode="wait",
            pause_timeout=0.05,
            poll_interval=0.02,
        )
        SupportAgent(sdk_timeout).issue_refund("ORD-11", 7000)

    # Approve via a test proxy that auto-approves on first approval poll -> tool runs + completes!
    class AutoApproveProxy:
        def request(self, method, url, **kwargs):
            resp = client.request(method, url, **kwargs)
            if method == "GET" and url.startswith("/v1/approvals/"):
                data = resp.json()
                if data["status"] == "PENDING":
                    client.post(
                        f"/v1/approvals/{data['approval_id']}/decide",
                        headers=admin_headers,
                        json={"decision": "APPROVE", "reviewer_note": "ok"},
                    )
                    return client.request(method, url, **kwargs)
            return resp

    ag_auto = SupportAgent(
        AegisFlowClient(
            http_client=AutoApproveProxy(),  # type: ignore[arg-type]
            api_key=agent_key,
            agent_id=agent_id,
            pause_mode="wait",
            pause_timeout=5.0,
            poll_interval=0.05,
        )
    )
    assert ag_auto.issue_refund("ORD-12", 7000) == "refunded 7000 for ORD-12"
    assert ag_auto.refunds == [7000]
    # Irreversible send_email waits for hold READY_TO_EXECUTE and executes
    assert ag_auto.send_email("u@example.com", "Receipt") == "sent to u@example.com"
    assert ag_auto.sent == ["u@example.com"]

    # Reject proxy -> ActionRejected
    class RejectProxy:
        def request(self, method, url, **kwargs):
            resp = client.request(method, url, **kwargs)
            if method == "GET" and url.startswith("/v1/approvals/"):
                data = resp.json()
                if data["status"] == "PENDING":
                    client.post(
                        f"/v1/approvals/{data['approval_id']}/decide",
                        headers=admin_headers,
                        json={"decision": "REJECT", "reviewer_note": "no"},
                    )
                    return client.request(method, url, **kwargs)
            return resp

    ag_rej = SupportAgent(
        AegisFlowClient(
            http_client=RejectProxy(),  # type: ignore[arg-type]
            api_key=agent_key,
            agent_id=agent_id,
            pause_mode="wait",
            pause_timeout=5.0,
            poll_interval=0.02,
        )
    )
    with pytest.raises(ActionRejected):
        ag_rej.issue_refund("ORD-13", 7000)
    assert ag_rej.refunds == []

    # Cancel hold proxy -> ActionCancelled
    class CancelHoldProxy:
        def request(self, method, url, **kwargs):
            resp = client.request(method, url, **kwargs)
            if method == "GET" and url.startswith("/v1/approvals/"):
                data = resp.json()
                if data["status"] == "PENDING":
                    client.post(
                        f"/v1/approvals/{data['approval_id']}/decide",
                        headers=admin_headers,
                        json={"decision": "APPROVE"},
                    )
                    return client.request(method, url, **kwargs)
            if method == "GET" and url.startswith("/v1/holds/"):
                data = resp.json()
                if data["status"] == "HELD":
                    client.post(f"/v1/holds/{data['hold_id']}/cancel", headers=admin_headers)
                    return client.request(method, url, **kwargs)
            return resp

    ag_cancel = SupportAgent(
        AegisFlowClient(
            http_client=CancelHoldProxy(),  # type: ignore[arg-type]
            api_key=agent_key,
            agent_id=agent_id,
            pause_mode="wait",
            pause_timeout=5.0,
            poll_interval=0.02,
        )
    )
    with pytest.raises(ActionCancelled):
        ag_cancel.send_email("cancel@example.com", "Wait")
    assert ag_cancel.sent == []


def test_sdk_network_retry_same_idempotency_fail_open_and_uncertain_verify(client, admin_headers):
    agent_id, agent_key = _new_agent_with_key(client, admin_headers, "net-ag")
    seen_idem_keys = []
    attempts = {"eval": 0}

    class FlakyTransport(httpx.BaseTransport):
        def handle_request(self, request: httpx.Request) -> httpx.Response:
            if request.url.path == "/v1/actions/evaluate":
                body = json.loads(request.content.decode("utf-8"))
                seen_idem_keys.append(body["idempotency_key"])
                attempts["eval"] += 1
                if attempts["eval"] == 1:
                    raise httpx.ConnectError("transient network drop", request=request)
            resp = client.request(
                request.method,
                request.url.path,
                headers=dict(request.headers),
                content=request.content,
            )
            return httpx.Response(resp.status_code, headers=resp.headers, content=resp.content)

    sdk = AegisFlowClient(
        base_url="http://testserver",
        api_key=agent_key,
        agent_id=agent_id,
        transport=FlakyTransport(),
        max_retries=2,
    )

    @guard(action="get_order", client=sdk)
    def lookup(order_id: str) -> str:
        return f"order:{order_id}"

    assert lookup("ORD-99") == "order:ORD-99"
    # Network error retried once with the EXACT SAME idempotency_key
    assert len(seen_idem_keys) == 2
    assert seen_idem_keys[0] == seen_idem_keys[1]

    # Dead transport: fail-closed by default; fail-open ONLY for AEGIS_FAIL_OPEN_ACTIONS
    class DeadTransport(httpx.BaseTransport):
        def handle_request(self, request: httpx.Request) -> httpx.Response:
            raise httpx.ConnectError("gateway down", request=request)

    sdk_closed = AegisFlowClient(
        base_url="http://testserver",
        api_key=agent_key,
        agent_id=agent_id,
        transport=DeadTransport(),
        max_retries=0,
        fail_mode="closed",
    )
    with pytest.raises(GatewayUnavailable):
        wrap_tools({"get_order": lambda order_id: "ok"}, client=sdk_closed)["get_order"]("O1")

    sdk_partial_open = AegisFlowClient(
        base_url="http://testserver",
        api_key=agent_key,
        agent_id=agent_id,
        transport=DeadTransport(),
        max_retries=0,
        fail_mode="open",
        fail_open_actions=["get_order"],
    )
    open_tools = wrap_tools(
        {"get_order": lambda order_id: "safe-ok", "issue_refund": lambda order_id, amount: "no"},
        client=sdk_partial_open,
    )
    assert open_tools["get_order"]("O1") == "safe-ok"
    with pytest.raises(GatewayUnavailable):
        open_tools["issue_refund"]("O1", 100)

    # /complete failure after retries must warn & NOT mask tool return value
    class CompleteFailClient:
        def request(self, method, url, **kwargs):
            if url.endswith("/complete"):
                raise httpx.ConnectError("complete failed")
            return client.request(method, url, **kwargs)

    sdk_comp_fail = AegisFlowClient(
        http_client=CompleteFailClient(),  # type: ignore[arg-type]
        api_key=agent_key,
        agent_id=agent_id,
        max_retries=0,
    )
    assert (
        wrap_tools({"get_order": lambda order_id: "masked-never"}, client=sdk_comp_fail)["get_order"]("O2")
        == "masked-never"
    )

    # FAILED COMPENSATABLE step without verify_fn -> needs-manual-check in rollback_chain
    sdk_plain = AegisFlowClient(http_client=client, api_key=agent_key, agent_id=agent_id)
    with sdk_plain.chain() as ch:
        fail_tool = wrap_tools(
            {
                "issue_refund": lambda order_id, amount: (_ for _ in ()).throw(RuntimeError("boom")),
            },
            client=sdk_plain,
        )["issue_refund"]
        with pytest.raises(RuntimeError, match="boom"):
            fail_tool("ORD-F", 500)
    rep = sdk_plain.rollback_chain(ch.chain_id)
    assert len(rep) == 1
    assert rep[0].effect_uncertain is True
    assert rep[0].sdk_status == "needs-manual-check"


def test_async_sdk_client_and_env_config(monkeypatch, client, admin_headers):
    from backend.app.main import app

    agent_id, agent_key = _new_agent_with_key(client, admin_headers, "async-ag")
    monkeypatch.setenv("AGENTS_GUARDRAIL_URL", "http://testserver")
    monkeypatch.setenv("AGENTS_GUARDRAIL_API_KEY", agent_key)
    monkeypatch.setenv("AGENT_ID", agent_id)
    monkeypatch.setenv("AEGIS_FAIL_MODE", "closed")
    monkeypatch.setenv("AEGIS_PAUSE_MODE", "raise")

    cfg = AegisConfig.from_env()
    assert cfg.agent_id == agent_id
    assert agent_key not in repr(cfg)

    async def _run():
        async with AsyncAegisFlowClient(
            config=cfg,
            transport=httpx.ASGITransport(app=app),
        ) as async_sdk:
            @async_sdk.guard(action="get_order")
            async def fetch_order(order_id: str) -> str:
                return f"async:{order_id}"

            async with async_sdk.chain() as ch:
                out = await fetch_order("ORD-ASYNC")
                assert out == "async:ORD-ASYNC"
                assert ch.next_index == 1

    asyncio.run(_run())
