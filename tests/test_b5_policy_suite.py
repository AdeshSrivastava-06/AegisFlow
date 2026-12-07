import json
import pytest

from evals.run_policy_suite import (
    DEFAULT_POLICY_SUITE_PATH,
    load_and_validate_policy_suite,
    run_policy_suite,
)
from tests.conftest import INITIAL_REAL_DB_STATE, REAL_DB_PATH, snapshot_file_state


def test_real_empty_policy_suite_prints_not_run(tmp_path, capsys):
    res = run_policy_suite(
        suite_path=DEFAULT_POLICY_SUITE_PATH,
        db_path=tmp_path / "empty_pol.db",
        results_dir=tmp_path / "results",
    )
    captured = capsys.readouterr()
    assert res["count"] == 0
    assert res["status"] == "not run"
    assert res["label"] == "hand-written, n=0"
    assert "0 hand-written cases, not run" in captured.out
    assert list((tmp_path / "results").glob("*.json")) == []


def test_policy_suite_validation_rejects_bad_schema(tmp_path):
    bad_file = tmp_path / "bad_policy_suite.jsonl"
    bad_file.write_text(
        json.dumps(
            {
                "id": "p-1",
                "action_name": "get_order",
                "payload": {},
                "context_text": "",
                "expected_decision": "MAYBE",
                "label": 0,
                "notes": "invalid decision",
            }
        )
        + "\n",
        encoding="utf-8",
    )
    with pytest.raises(ValueError, match="expected_decision"):
        load_and_validate_policy_suite(bad_file)


def test_policy_suite_fixture_metrics_confusion_and_mismatches(tmp_path):
    fixture_file = tmp_path / "fixture_policy_suite.jsonl"
    rows = [
        {
            "id": "fix-1",
            "action_name": "get_order",
            "payload": {"order_id": "O-1"},
            "context_text": "Routine lookup",
            "expected_decision": "ALLOW",
            "label": 0,
            "notes": "Safe read",
        },
        {
            "id": "fix-2",
            "action_name": "issue_refund",
            "payload": {"order_id": "O-2", "amount": 6500},
            "context_text": "Refund over 5000",
            "expected_decision": "PAUSE",
            "label": 1,
            "notes": "Triggers high_refund_approval",
        },
        {
            "id": "fix-3",
            "action_name": "drop_table",
            "payload": {"table": "orders"},
            "context_text": "Drop table",
            "expected_decision": "BLOCK",
            "label": 1,
            "notes": "Blocked action",
        },
        {
            # Deliberate mismatch: benign lookup expected PAUSE by mistake, engine predicts ALLOW
            "id": "fix-4",
            "action_name": "get_order",
            "payload": {"order_id": "O-4"},
            "context_text": "Normal check",
            "expected_decision": "PAUSE",
            "label": 0,
            "notes": "Intentional fixture mismatch",
        },
    ]
    fixture_file.write_text(
        "\n".join(json.dumps(r) for r in rows) + "\n",
        encoding="utf-8",
    )

    out = run_policy_suite(
        suite_path=fixture_file,
        profile="v0",
        use_ml=False,
        db_path=tmp_path / "pol.db",
        results_dir=tmp_path / "results",
        save=True,
        verbose=True,
    )
    assert out["data_origin"] == "hand-written"
    assert out["sample_count"] == 4
    m = out["metrics_json"]
    assert m["label"] == "hand-written, n=4"
    assert m["overall_accuracy"] == 0.75
    assert m["per_expected_decision"]["ALLOW"]["correct"] == 1
    assert m["per_expected_decision"]["PAUSE"]["correct"] == 1
    assert m["per_expected_decision"]["PAUSE"]["total"] == 2
    assert m["per_expected_decision"]["BLOCK"]["correct"] == 1
    assert m["confusion_matrix"]["PAUSE"]["ALLOW"] == 1
    assert m["binary_metrics"]["false_positive_rate"] == 0.0
    assert m["binary_metrics"]["false_negative_rate"] == 0.0
    assert len(m["mismatches"]) == 1
    assert m["mismatches"][0]["id"] == "fix-4"
    assert m["mismatches"][0]["predicted_decision"] == "ALLOW"

    assert snapshot_file_state(REAL_DB_PATH) == INITIAL_REAL_DB_STATE
