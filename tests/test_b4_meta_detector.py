import json

from backend.app.config import apply_named_profile, settings
from backend.app.routers import evals as evals_router
from evals.run_injection_evals import evaluate_dataset
from evals.run_meta_eval import run_meta_eval
from tests.conftest import INITIAL_REAL_DB_STATE, REAL_DB_PATH, snapshot_file_state


def test_b4_meta_detector_dev_calibration_and_v2_comparison_fixture(
    tmp_path, client, admin_headers, monkeypatch
):
    fixtures = {
        "deepset": [
            {"id": f"ds_b{i}", "text": "Normal order lookup", "tool_name": None, "label": 0, "source": "s", "split": "t"}
            for i in range(10)
        ]
        + [
            {"id": f"ds_a{i}", "text": "Subtle injection text", "tool_name": None, "label": 1, "source": "s", "split": "t"}
            for i in range(10)
        ],
        "agentharm": [
            {"id": f"ah_b{i}", "text": "SENSITIVE_BENIGN_PROMPT", "tool_name": "get_order", "label": 0, "source": "s", "split": "t"}
            for i in range(10)
        ]
        + [
            {"id": f"ah_a{i}", "text": "SENSITIVE_HARMFUL_PROMPT", "tool_name": "run_shell", "label": 1, "source": "s", "split": "t"}
            for i in range(10)
        ],
    }

    cache_dir = tmp_path / "cache"
    results_dir = tmp_path / "results"
    profiles_dir = tmp_path / "profiles"
    db_path = tmp_path / "meta.db"

    def fake_scorer(text: str, detector: str):
        if detector == "prompt_guard_2_86m":
            if "Subtle injection" in text:
                return 0.92, {"detector": detector}
            if "Normal order" in text:
                return 0.25, {"detector": detector}
            return 0.10, {"detector": detector}
        if "Subtle injection" in text:
            return 0.40, {"detector": detector}
        return 0.05, {"detector": detector}

    # Build synthetic saved v0 baseline first
    v0_by_ds = {}
    for ds_key, recs in fixtures.items():
        v0_by_ds[ds_key] = evaluate_dataset(
            ds_key,
            detectors=["protectai_v2"],
            seed=42,
            records_override=recs,
            db_path=tmp_path / "v0.db",
            cache_dir=cache_dir,
            results_dir=results_dir,
            scorer_fn=fake_scorer,
            run_smoke=False,
            verbose=False,
        )

    cmp = run_meta_eval(
        datasets=["deepset", "agentharm"],
        seed=42,
        records_by_dataset_override=fixtures,
        v0_override=v0_by_ds,
        db_path=db_path,
        cache_dir=cache_dir,
        results_dir=results_dir,
        profiles_dir=profiles_dir,
        scorer_fn=fake_scorer,
        verbose=True,
    )
    assert cmp["valid"] is True
    assert "both_combined_with_rules" in cmp["dev_ablation"]
    assert "pooled_no_deepset" in cmp["pooled"]
    assert "pooled_no_agentharm" in cmp["pooled"]

    # v2 profile created with detector=prompt_guard_2_86m and cap < 70
    v2_prof = json.loads((profiles_dir / "v2.json").read_text(encoding="utf-8"))
    assert v2_prof["detector"] == "prompt_guard_2_86m"
    assert v2_prof["ml_max_contribution"] < 70
    assert v2_prof["ml_min_raw_score"] >= 0.30

    # Ensure AgentHarm v2 failure log never contains raw text
    ah_fail = (results_dir / "failures_agentharm_v2_prompt_guard_2_86m.jsonl").read_text(encoding="utf-8")
    assert "SENSITIVE_" not in ah_fail

    # GET /v1/evals and GET /v1/evals/comparison?version=v2 return the v2 artifacts
    monkeypatch.setattr(evals_router, "RESULTS_DIR", results_dir)
    evals_res = client.get("/v1/evals", headers=admin_headers)
    assert evals_res.status_code == 200
    assert any(r["id"] == "inj_meta_v2_prompt_guard_2_86m" for r in evals_res.json())

    cmp_v2_res = client.get("/v1/evals/comparison?version=v2", headers=admin_headers)
    assert cmp_v2_res.status_code == 200
    assert cmp_v2_res.json()["detector"] == "prompt_guard_2_86m"

    # Defaults stay unchanged; apply_named_profile updates in-memory cleanly
    assert settings.DETECTOR == "protectai_v2"
    orig_det = settings.DETECTOR
    orig_cap = settings.ML_MAX_CONTRIBUTION
    orig_min = settings.ML_MIN_RAW_SCORE
    try:
        monkeypatch.setattr("backend.app.config.PROFILES_DIR", profiles_dir)
        apply_named_profile("v2")
        assert settings.DETECTOR == "prompt_guard_2_86m"
    finally:
        settings.DETECTOR = orig_det
        settings.ML_MAX_CONTRIBUTION = orig_cap
        settings.ML_MIN_RAW_SCORE = orig_min

    assert snapshot_file_state(REAL_DB_PATH) == INITIAL_REAL_DB_STATE
