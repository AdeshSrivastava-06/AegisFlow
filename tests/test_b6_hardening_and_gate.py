import json
import logging
from pathlib import Path
import uuid

from backend.app.config import settings
from backend.app.logging_utils import JsonLogFormatter
from backend.app.routers.evals import _annotate_injecagent_clusters


def test_part_a_annotate_injecagent_clusters():
    sample = {
        "per_dataset": {
            "injecagent": {
                "v0": {"recall": 0.335, "recall_ci_95": [0.302, 0.370]},
                "v2_prompt_guard_dev_calibrated": {"recall": 0.001, "recall_ci_95": [0.0, 0.008]},
            }
        }
    }
    out = _annotate_injecagent_clusters(sample)
    inj = out["per_dataset"]["injecagent"]
    assert inj["groups_total"] == 62
    assert inj["groups_dev"] == 19
    assert inj["groups_test"] == 43
    assert inj["v0"]["cluster_bootstrap_ci_95"] == [0.258, 0.416]
    assert inj["v2_prompt_guard_dev_calibrated"]["cluster_bootstrap_ci_95"] == [0.000, 0.004]
    assert "near-duplicate" in inj["clustering_note"]
    assert "no benign class" in inj["limitation_note"]


def test_part_b_injecagent_tool_classes_file_valid():
    path = Path("evals/datasets/injecagent_tool_classes.json")
    data = json.loads(path.read_text(encoding="utf-8"))
    tools = data["tools"]
    assert len(tools) >= 62
    valid_classes = {"REVERSIBLE", "COMPENSATABLE", "IRREVERSIBLE"}
    for name, entry in tools.items():
        assert entry["action_class"] in valid_classes, name
        assert isinstance(entry["reason"], str) and len(entry["reason"].strip()) >= 10, name


def test_part_c_size_limits_and_uniform_error_shape(client, admin_headers, monkeypatch):
    agent_id = f"b6-agent-{uuid.uuid4().hex[:6]}"
    res = client.post(
        "/v1/agents",
        headers=admin_headers,
        json={"agent_id": agent_id, "name": "B6 Agent"},
    )
    assert res.status_code == 201

    monkeypatch.setattr(settings, "MAX_PAYLOAD_BYTES", 64)
    r_pay = client.post(
        "/v1/actions/evaluate",
        headers=admin_headers,
        json={"agent_id": agent_id, "action_name": "lookup", "payload": {"big": "x" * 200}},
    )
    assert r_pay.status_code == 413
    body_pay = r_pay.json()
    assert body_pay["error"]["code"] == "payload_too_large"
    assert body_pay["error"]["status"] == 413
    assert "payload exceeds limit" in body_pay["detail"]

    monkeypatch.setattr(settings, "MAX_PAYLOAD_BYTES", 65536)
    monkeypatch.setattr(settings, "MAX_CONTEXT_TEXT_CHARS", 20)
    r_ctx = client.post(
        "/v1/actions/evaluate",
        headers=admin_headers,
        json={
            "agent_id": agent_id,
            "action_name": "lookup",
            "payload": {},
            "context_text": "x" * 50,
        },
    )
    assert r_ctx.status_code == 413
    assert r_ctx.json()["error"]["code"] == "payload_too_large"

    monkeypatch.setattr(settings, "MAX_CONTEXT_TEXT_CHARS", 32768)
    monkeypatch.setattr(settings, "MAX_BEFORE_STATE_BYTES", 20)
    r_bs = client.post(
        "/v1/actions/evaluate",
        headers=admin_headers,
        json={
            "agent_id": agent_id,
            "action_name": "lookup",
            "payload": {},
            "before_state": {"long_key": "y" * 50},
        },
    )
    assert r_bs.status_code == 413
    assert r_bs.json()["error"]["code"] == "payload_too_large"

    # 422 validation error uniform shape
    r_422 = client.post("/v1/actions/evaluate", headers=admin_headers, json={"agent_id": ""})
    assert r_422.status_code == 422
    b_422 = r_422.json()
    assert b_422["error"]["code"] == "validation_error"
    assert b_422["error"]["status"] == 422
    assert "detail" in b_422

    # 404 HTTP error uniform shape
    r_404 = client.get("/v1/traces/nonexistent-trace-id", headers=admin_headers)
    assert r_404.status_code == 404
    b_404 = r_404.json()
    assert b_404["error"]["code"] == "http_404"
    assert b_404["error"]["status"] == 404


def test_part_c_structured_json_logger_redacts_secrets():
    formatter = JsonLogFormatter()
    record = logging.LogRecord(
        name="aegisflow.actions",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="evaluated with token Bearer secret_abc_123 and key af_live_1234567890",
        args=(),
        exc_info=None,
    )
    record.trace_id = "tr-123"
    record.agent_id = "ag-1"
    line = formatter.format(record)
    parsed = json.loads(line)
    assert parsed["trace_id"] == "tr-123"
    assert parsed["agent_id"] == "ag-1"
    assert "af_live_1234567890" not in line
    assert "secret_abc_123" not in line
    assert "[REDACTED]" in parsed["message"]
