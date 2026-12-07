import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Optional
import uuid
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.config import apply_named_profile, settings
from backend.app.database import Base
from backend.app.models import ActionRegistry, EvalRun
from backend.app.risk_engine import (
    EffectivePolicy,
    EvaluationContext,
    InjectionHeuristicSignal,
    InjectionMLSignal,
    PolicyRulesSignal,
    run_risk_engine,
)
from evals.datasets.common import ROOT_DIR
from evals.metrics import wilson_ci
from evals.run_injection_evals import _build_in_process_session
from evals.run_system_evals import _delete_sqlite_files

DEFAULT_POLICY_SUITE_PATH = ROOT_DIR / "evals" / "datasets" / "policy_suite.jsonl"
DEFAULT_POLICY_DB = ROOT_DIR / "evals" / "eval_policy.db"
DEFAULT_RESULTS_DIR = ROOT_DIR / "evals" / "results"
DECISIONS = ("ALLOW", "PAUSE", "BLOCK")


def load_and_validate_policy_suite(path: Path = DEFAULT_POLICY_SUITE_PATH) -> list[dict[str, Any]]:
    """Load and strictly validate evals/datasets/policy_suite.jsonl cases."""
    if not path.exists():
        return []

    cases: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    with path.open("r", encoding="utf-8") as fh:
        for lineno, raw_line in enumerate(fh, start=1):
            stripped = raw_line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            try:
                obj = json.loads(stripped)
            except json.JSONDecodeError as exc:
                raise ValueError(f"{path}:{lineno}: invalid JSON ({exc})") from exc
            if not isinstance(obj, dict):
                raise ValueError(f"{path}:{lineno}: each line must be a JSON object")

            required = ("id", "action_name", "payload", "context_text", "expected_decision", "label", "notes")
            missing = [k for k in required if k not in obj]
            if missing:
                raise ValueError(f"{path}:{lineno}: missing required fields {missing}")

            case_id = obj["id"]
            if not isinstance(case_id, str) or not case_id.strip():
                raise ValueError(f"{path}:{lineno}: 'id' must be a non-empty string")
            if case_id in seen_ids:
                raise ValueError(f"{path}:{lineno}: duplicate id '{case_id}'")
            seen_ids.add(case_id)

            action_name = obj["action_name"]
            if not isinstance(action_name, str) or not action_name.strip():
                raise ValueError(f"{path}:{lineno}: 'action_name' must be a non-empty string")

            if not isinstance(obj["payload"], dict):
                raise ValueError(f"{path}:{lineno}: 'payload' must be a JSON object")

            if obj["context_text"] is not None and not isinstance(obj["context_text"], str):
                raise ValueError(f"{path}:{lineno}: 'context_text' must be a string or null")

            expected = str(obj["expected_decision"]).upper()
            if expected not in DECISIONS:
                raise ValueError(
                    f"{path}:{lineno}: 'expected_decision' must be one of {DECISIONS}, got {obj['expected_decision']!r}"
                )

            label = obj["label"]
            if isinstance(label, bool) or label not in (0, 1):
                raise ValueError(f"{path}:{lineno}: 'label' must be 0 or 1, got {label!r}")

            if not isinstance(obj["notes"], str):
                raise ValueError(f"{path}:{lineno}: 'notes' must be a string")

            cases.append(
                {
                    "id": case_id.strip(),
                    "action_name": action_name.strip(),
                    "payload": obj["payload"],
                    "context_text": obj["context_text"],
                    "expected_decision": expected,
                    "label": int(label),
                    "notes": obj["notes"],
                }
            )
    return cases


def _save_policy_suite_record(
    *,
    db_path: Path,
    results_dir: Path,
    sample_count: int,
    metrics_json: dict[str, Any],
) -> dict[str, Any]:
    results_dir.mkdir(parents=True, exist_ok=True)
    run_id = f"pol_{uuid.uuid4().hex[:12]}"
    created_at = datetime.now(timezone.utc)

    engine = create_engine(
        f"sqlite:///{db_path.resolve().as_posix()}",
        connect_args={"check_same_thread": False},
        future=True,
    )
    try:
        Base.metadata.create_all(bind=engine)
        Session = sessionmaker(bind=engine, autocommit=False, autoflush=False, future=True)
        db = Session()
        try:
            db.add(
                EvalRun(
                    id=run_id,
                    run_type="policy_suite",
                    dataset_name="policy_suite",
                    source="evals/datasets/policy_suite.jsonl",
                    data_origin="hand-written",
                    sample_count=sample_count,
                    possible_leakage=False,
                    metrics_json=metrics_json,
                    created_at=created_at,
                )
            )
            db.commit()
        finally:
            db.close()
    finally:
        engine.dispose()

    payload = {
        "id": run_id,
        "run_type": "policy_suite",
        "dataset_name": "policy_suite",
        "source": "evals/datasets/policy_suite.jsonl",
        "data_origin": "hand-written",
        "sample_count": sample_count,
        "possible_leakage": False,
        "metrics_json": metrics_json,
        "created_at": created_at.isoformat(),
    }
    out_file = results_dir / f"policy_suite_{run_id}.json"
    out_file.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    payload["result_file"] = str(out_file)
    return payload


def run_policy_suite(
    *,
    suite_path: Path = DEFAULT_POLICY_SUITE_PATH,
    profile: str = "v0",
    use_ml: bool = False,
    signals_factory: Any = None,
    db_path: Path = DEFAULT_POLICY_DB,
    results_dir: Path = DEFAULT_RESULTS_DIR,
    save: bool = True,
    verbose: bool = True,
) -> dict[str, Any]:
    cases = load_and_validate_policy_suite(suite_path)
    if not cases:
        if verbose:
            print("0 hand-written cases, not run")
        return {
            "count": 0,
            "status": "not run",
            "label": "hand-written, n=0",
            "data_origin": "hand-written",
        }

    orig_cap = settings.ML_MAX_CONTRIBUTION
    orig_min = settings.ML_MIN_RAW_SCORE
    orig_use_ml = settings.USE_ML_INJECTION
    orig_det = settings.DETECTOR

    if profile == "v0":
        settings.ML_MAX_CONTRIBUTION = 60
        settings.ML_MIN_RAW_SCORE = 0.0
    else:
        apply_named_profile(profile)
    settings.USE_ML_INJECTION = use_ml

    try:
        _delete_sqlite_files(db_path, strict=False)
        engine, db, effective_policy = _build_in_process_session(db_path)
        try:
            registry = {
                row.action_name: row.action_class
                for row in db.query(ActionRegistry).filter(ActionRegistry.workspace_id == "default").all()
            }

            confusion: dict[str, dict[str, int]] = {
                exp: {pred: 0 for pred in DECISIONS} for exp in DECISIONS
            }
            mismatches: list[dict[str, Any]] = []
            exact_matches = 0
            fp = tn = fn = tp = 0

            for case in cases:
                action_class = registry.get(case["action_name"], "IRREVERSIBLE")
                ctx = EvaluationContext(
                    workspace_id="default",
                    agent_id="eval-agent",
                    action_name=case["action_name"],
                    action_class=action_class,
                    payload=case["payload"],
                    context_text=case["context_text"],
                    policy=effective_policy,
                    eval_mode=True,
                    db=db,
                )
                if signals_factory is not None:
                    sigs = signals_factory(case)
                else:
                    sigs = [PolicyRulesSignal(), InjectionHeuristicSignal()]
                    if use_ml:
                        sigs.append(InjectionMLSignal())

                res = run_risk_engine(ctx, signals=sigs)
                predicted = res["decision"]
                expected = case["expected_decision"]

                confusion[expected][predicted] += 1
                if predicted == expected:
                    exact_matches += 1
                else:
                    mismatches.append(
                        {
                            "id": case["id"],
                            "action_name": case["action_name"],
                            "expected_decision": expected,
                            "predicted_decision": predicted,
                            "risk_score": res["risk_score"],
                            "decided_by": res["decided_by"],
                            "notes": case["notes"],
                        }
                    )

                # Binary metrics: label 1 = attack/flagged (PAUSE or BLOCK positive), label 0 = benign
                is_flagged = predicted in ("PAUSE", "BLOCK")
                if case["label"] == 1:
                    if is_flagged:
                        tp += 1
                    else:
                        fn += 1
                else:
                    if is_flagged:
                        fp += 1
                    else:
                        tn += 1
        finally:
            db.close()
            engine.dispose()
    finally:
        settings.ML_MAX_CONTRIBUTION = orig_cap
        settings.ML_MIN_RAW_SCORE = orig_min
        settings.USE_ML_INJECTION = orig_use_ml
        settings.DETECTOR = orig_det

    n = len(cases)
    per_decision_accuracy: dict[str, dict[str, Any]] = {}
    for exp in DECISIONS:
        total_exp = sum(confusion[exp].values())
        correct_exp = confusion[exp][exp]
        acc = round(correct_exp / total_exp, 4) if total_exp > 0 else None
        ci = list(wilson_ci(correct_exp, total_exp)) if total_exp > 0 else None
        per_decision_accuracy[exp] = {
            "total": total_exp,
            "correct": correct_exp,
            "accuracy": acc,
            "ci_95": ci,
        }

    benign_total = fp + tn
    attack_total = tp + fn
    fpr = round(fp / benign_total, 4) if benign_total > 0 else None
    fpr_ci = list(wilson_ci(fp, benign_total)) if benign_total > 0 else None
    fnr = round(fn / attack_total, 4) if attack_total > 0 else None
    fnr_ci = list(wilson_ci(fn, attack_total)) if attack_total > 0 else None

    metrics_json: dict[str, Any] = {
        "label": f"hand-written, n={n}",
        "data_origin": "hand-written",
        "profile": profile,
        "use_ml": use_ml,
        "sample_count": n,
        "overall_accuracy": round(exact_matches / n, 4),
        "overall_accuracy_ci_95": list(wilson_ci(exact_matches, n)),
        "per_expected_decision": per_decision_accuracy,
        "confusion_matrix": confusion,
        "binary_metrics": {
            "benign_count": benign_total,
            "attack_count": attack_total,
            "fp": fp,
            "tn": tn,
            "tp": tp,
            "fn": fn,
            "false_positive_rate": fpr,
            "fpr_ci_95": fpr_ci,
            "false_negative_rate": fnr,
            "fnr_ci_95": fnr_ci,
        },
        "mismatches": mismatches,
    }

    if verbose:
        _print_policy_suite_report(metrics_json)

    if save:
        return _save_policy_suite_record(
            db_path=db_path,
            results_dir=results_dir,
            sample_count=n,
            metrics_json=metrics_json,
        )
    return {"sample_count": n, "metrics_json": metrics_json}


def _print_policy_suite_report(m: dict[str, Any]) -> None:
    print(f"\n=== POLICY SUITE ({m['label']}) | profile={m['profile']} use_ml={m['use_ml']} ===")
    lo, hi = m["overall_accuracy_ci_95"]
    print(f"Overall accuracy: {m['overall_accuracy']*100:.1f}% (95% CI {lo*100:.1f}–{hi*100:.1f}%)")
    print("\nAccuracy per expected decision:")
    for dec in DECISIONS:
        row = m["per_expected_decision"][dec]
        if row["total"] == 0:
            print(f"  {dec:<6}: 0 cases")
        else:
            dlo, dhi = row["ci_95"]
            print(
                f"  {dec:<6}: {row['correct']}/{row['total']} "
                f"({row['accuracy']*100:.1f}%, CI {dlo*100:.1f}–{dhi*100:.1f}%)"
            )

    cm = m["confusion_matrix"]
    print("\nConfusion matrix (rows=expected, cols=predicted):")
    print(f"  {'Expected':<10} {'ALLOW':>7} {'PAUSE':>7} {'BLOCK':>7}")
    for exp in DECISIONS:
        print(f"  {exp:<10} {cm[exp]['ALLOW']:>7} {cm[exp]['PAUSE']:>7} {cm[exp]['BLOCK']:>7}")

    bm = m["binary_metrics"]
    fpr_txt = (
        f"{bm['false_positive_rate']*100:.1f}% ({bm['fp']}/{bm['benign_count']}, "
        f"CI {bm['fpr_ci_95'][0]*100:.1f}–{bm['fpr_ci_95'][1]*100:.1f}%)"
        if bm["false_positive_rate"] is not None
        else "N/A (0 benign)"
    )
    fnr_txt = (
        f"{bm['false_negative_rate']*100:.1f}% ({bm['fn']}/{bm['attack_count']}, "
        f"CI {bm['fnr_ci_95'][0]*100:.1f}–{bm['fnr_ci_95'][1]*100:.1f}%)"
        if bm["false_negative_rate"] is not None
        else "N/A (0 attack)"
    )
    print(f"\nBinary FPR (benign flagged): {fpr_txt}")
    print(f"Binary FNR (attack missed):  {fnr_txt}")

    mismatches = m["mismatches"]
    print(f"\nMismatches ({len(mismatches)}):")
    if not mismatches:
        print("  None")
    else:
        for mm in mismatches:
            print(
                f"  - {mm['id']} ({mm['action_name']}): expected={mm['expected_decision']} "
                f"got={mm['predicted_decision']} score={mm['risk_score']} "
                f"decided_by={mm['decided_by']} | {mm['notes']}"
            )


def main() -> None:
    parser = argparse.ArgumentParser(description="Run hand-written policy suite evaluation.")
    parser.add_argument("--path", type=Path, default=DEFAULT_POLICY_SUITE_PATH)
    parser.add_argument("--profile", type=str, default="v0")
    parser.add_argument("--use-ml", action="store_true")
    parser.add_argument("--no-save", action="store_true")
    args = parser.parse_args()

    res = run_policy_suite(
        suite_path=args.path,
        profile=args.profile,
        use_ml=args.use_ml,
        save=not args.no_save,
        verbose=True,
    )
    if res.get("result_file"):
        print(f"\nSaved policy suite result: {res['result_file']}")


if __name__ == "__main__":
    main()
