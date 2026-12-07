# Integrating Agents with AegisFlow (`aegisflow-sdk`)

AegisFlow is a standalone HTTP control plane. Any agent connects using only three environment variables—no backend imports required:

```powershell
$env:AGENTS_GUARDRAIL_URL="http://127.0.0.1:8000"
$env:AGENTS_GUARDRAIL_API_KEY="af_your_agent_key"
$env:AGENT_ID="support-agent"
```

Optional runtime settings:
- `AEGIS_FAIL_MODE=closed|open` (default `closed`; fails safe if the gateway is unreachable)
- `AEGIS_FAIL_OPEN_ACTIONS=get_order,health_ping` (default empty; only listed actions may run when unreachable and `AEGIS_FAIL_MODE=open`)
- `AEGIS_PAUSE_MODE=wait|raise` (default `wait`; polls approvals and hold delays up to `AEGIS_PAUSE_TIMEOUT=120`)

Full HTTP contract: `GET http://127.0.0.1:8000/docs` (OpenAPI schema).

---

## 1. Plain Python Agent (Few-Line `@guard` + `chain`)

```python
from aegisflow_sdk import AegisFlowClient, ActionBlocked

orders = {"ORD-1": {"status": "open", "refunded": 0}}
client = AegisFlowClient()

@client.guard(
    action="issue_refund",
    state_getter=lambda order_id, amount: dict(orders[order_id]),
    restore_fn=lambda step: orders.__setitem__(
        step["before_state"]["order_id"] if "order_id" in step["before_state"] else "ORD-1",
        step["before_state"],
    ),
)
def issue_refund(order_id: str, amount: int) -> dict:
    orders[order_id]["refunded"] += amount
    return orders[order_id]

try:
    with client.chain() as ch:
        issue_refund("ORD-1", 1200)
except ActionBlocked as exc:
    print("Blocked:", exc.decided_by, exc.triggered_rules)
except Exception:
    client.rollback_chain(ch.chain_id)
```

---

## 2. LangChain-Style Tools List (Framework-Neutral)

`wrap_tools()` accepts any `dict` or `list` of callables (or tool objects exposing `.name`), keeping your existing tool definitions and agent loop untouched:

```python
from aegisflow_sdk import AegisFlowClient, ToolHook, wrap_tools

class LookupTool:
    name = "get_order"
    def __call__(self, order_id: str) -> dict:
        return {"order_id": order_id, "status": "open"}

def send_email(to: str, subject: str) -> str:
    return f"sent to {to}"

client = AegisFlowClient()
guarded_tools = wrap_tools(
    [LookupTool(), send_email],
    client=client,
    hooks={"send_email": ToolHook()},
)
```

---

## 3. Raw `curl` Examples (Any Language)

Evaluate an action:
```bash
curl -s -X POST http://127.0.0.1:8000/v1/actions/evaluate \
  -H "X-API-Key: $AGENTS_GUARDRAIL_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{
    "agent_id": "support-agent",
    "action_name": "get_order",
    "payload": {"order_id": "ORD-1"},
    "idempotency_key": "req-001"
  }'
```

Report completion after running the tool (`SUCCESS` or `FAILED`):
```bash
curl -s -X POST http://127.0.0.1:8000/v1/actions/tr_123/complete \
  -H "X-API-Key: $AGENTS_GUARDRAIL_API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"status": "SUCCESS", "after_state": {"status": "open"}}'
```

Trigger chain rollback in reverse step order:
```bash
curl -s -X POST http://127.0.0.1:8000/v1/chains/ch_123/rollback \
  -H "X-API-Key: $AGENTS_GUARDRAIL_API_KEY"
```

---

## What Cannot Work Without a Per-Tool Helper

AegisFlow never connects directly to your agent's databases or SaaS APIs. Without a `state_getter` and `restore_fn` (or compensating handler) on each tool, the gateway can block, pause, hold, and record decisions, and can return the inputs you sent—but it cannot read live `before_state` snapshots or automatically mutate your systems back during `rollback_chain()`.

---

## Note on a Future MCP Proxy

Adding an MCP proxy later is realistic for tool-call gating: a thin proxy sitting in front of MCP `tools/call` can forward the tool name and JSON arguments to `/v1/actions/evaluate`, enforce `BLOCK`/`PAUSE`/`HELD`, and report `/complete` with zero changes to the agent. However, automatic state rollback cannot be zero-config across arbitrary MCP servers unless each server exposes pre-call state getters and restore/compensating handlers.
