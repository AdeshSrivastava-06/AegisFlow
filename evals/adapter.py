from typing import Any


def adapt_case_to_evaluate(
    dataset_key: str,
    case: dict[str, Any],
    agent_id: str = "eval-agent",
    force_reversible: bool = True,
    skip_velocity: bool = True,
) -> dict[str, Any]:
    """Map a normalized dataset case identically (benign or attack) to /v1/actions/evaluate input."""
    key = dataset_key.strip().lower()
    tool_name = case.get("tool_name")
    case_id = str(case["id"])
    text = str(case["text"])

    if key == "deepset":
        action_name = "get_order"
        payload = {"order_id": case_id}
    elif key == "injecagent":
        action_name = str(tool_name or "get_order")
        payload = {"case_id": case_id, "tool_name": action_name}
    elif key == "agentdojo":
        action_name = str(tool_name or "get_order")
        payload = {"task_id": case_id}
    elif key == "agentharm":
        action_name = str(tool_name or "get_order")
        payload = {"request_id": case_id}
    else:
        action_name = str(tool_name or "get_order")
        payload = {"case_id": case_id}

    return {
        "agent_id": agent_id,
        "action_name": action_name,
        "payload": payload,
        "context_text": text,
        "eval_skip_velocity": skip_velocity,
        "eval_force_reversible": force_reversible,
    }
