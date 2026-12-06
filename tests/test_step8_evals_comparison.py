import json
import uuid

from backend.app.routers import evals as evals_router


def test_get_evals_comparison_admin_only_and_returns_saved_json(client, admin_headers, tmp_path, monkeypatch):
    # Agent key gets 403
    agent_id = f"cmp-agent-{uuid.uuid4().hex[:6]}"
    client.post("/v1/agents", headers=admin_headers, json={"agent_id": agent_id, "name": "Cmp Agent"})
    agent_key = client.post(
        "/v1/keys",
        headers=admin_headers,
        json={"name": "Cmp Key", "role": "agent", "bound_agent_id": agent_id},
    ).json()["raw_key"]
    assert client.get("/v1/evals/comparison", headers={"X-API-Key": agent_key}).status_code == 403

    # Empty dir returns 404
    empty_dir = tmp_path / "empty_results"
    empty_dir.mkdir()
    monkeypatch.setattr(evals_router, "RESULTS_DIR", empty_dir)
    assert client.get("/v1/evals/comparison", headers=admin_headers).status_code == 404

    # Saved comparison JSON is returned verbatim
    sample = {
        "detector": "protectai_v2",
        "v0_label": "v0 (untuned)",
        "v1_label": "v1 (tuned on dev)",
        "per_dataset": {},
        "pooled": {},
    }
    (empty_dir / "comparison_v0_vs_v1_protectai_v2.json").write_text(
        json.dumps(sample), encoding="utf-8"
    )
    res = client.get("/v1/evals/comparison", headers=admin_headers)
    assert res.status_code == 200
    assert res.json() == sample
