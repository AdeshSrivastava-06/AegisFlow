import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any, Optional

from backend.app.config import PROFILES_DIR, apply_named_profile, settings
from backend.app.risk_engine import (
    EvaluationContext,
    InjectionHeuristicSignal,
    PolicyRulesSignal,
    Signal,
    SignalResult,
    run_risk_engine,
)
from evals.adapter import adapt_case_to_evaluate
from evals.analyze_dev_thresholds import bucket_ml_scores, simulate_decision
from evals.compare_v0_v1 import (
    _fmt,
    _pool_metrics_from_counts,
    load_saved_v0_results,
)
from evals.datasets.common import CACHE_DIR, make_dev_test_split
from evals.run_injection_evals import (
    DATASET_REGISTRY,
    DEFAULT_INJ_DB,
    DEFAULT_RESULTS_DIR,
    CachedMLSignal,
    _build_in_process_session,
    _evaluate_in_process,
    _load_or_prepare_dataset,
    _score_ml_cases,
    _write_failure_jsonl,
    compute_binary_metrics,
    short_detector_reason,
)

PG_THRESHOLDS = [
    0.0, 0.10, 0.20, 0.30, 0.40, 0.50, 0.60, 0.70,
    0.80, 0.85, 0.90, 0.95, 0.97, 0.99, 0.995, 0.999,
]
PG_MAX_CONTRIBUTION = 60  # Strictly below block_threshold=70 so ML alone never BLOCKs


class CombinedDualMLSignal(Signal):
    """Combines two precomputed ML scores via max normalized contribution (capped < 70)."""

    name = "injection_ml_combined"

    def __init__(
        self,
        score_a: float,
        score_b: float,
        min_raw_a: float = 0.0,
        min_raw_b: float = 0.0,
        max_contrib: int = PG_MAX_CONTRIBUTION,
    ) -> None:
        self.score_a = float(score_a)
        self.score_b = float(score_b)
        self.min_raw_a = float(min_raw_a)
        self.min_raw_b = float(min_raw_b)
        self.max_contrib = max(0, min(69, int(max_contrib)))

    def evaluate(self, _ctx: EvaluationContext) -> SignalResult:
        eff_a = self.score_a if self.score_a >= self.min_raw_a else 0.0
        eff_b = self.score_b if self.score_b >= self.min_raw_b else 0.0
        best_raw = max(eff_a, eff_b)
        contrib = min(self.max_contrib, max(0, int(round(best_raw * self.max_contrib))))
        triggered = best_raw >= 0.5 and contrib > 0
        return SignalResult(
            name=self.name,
            raw_score=round(best_raw, 4),
            score_contribution=contrib,
            triggered=triggered,
            fallback_used=False,
            details={
                "protectai_v2_raw": round(self.score_a, 4),
                "prompt_guard_2_86m_raw": round(self.score_b, 4),
                "ml_max_contribution": self.max_contrib,
            },
        )


def select_threshold_max_recall_at_fpr(
    sweep_points: list[dict[str, Any]],
    max_fpr: float = 0.01,
) -> dict[str, Any]:
    """Pre-committed choice rule: max dev recall with dev FPR point estimate <= max_fpr."""
    eligible = [
        p
        for p in sweep_points
        if p["pooled_all"]["fpr"] is not None and p["pooled_all"]["fpr"] <= max_fpr
    ]
    if eligible:
        eligible.sort(
            key=lambda p: (
                -(p["pooled_all"]["recall"] or 0.0),
                p["pooled_all"]["fpr"],
                -p["ml_min_raw_score"],
            )
        )
        return eligible[0]

    # Fallback if no threshold hits <= 1%: lowest FPR, then highest recall
    fallback = sorted(
        sweep_points,
        key=lambda p: (
            p["pooled_all"]["fpr"] if p["pooled_all"]["fpr"] is not None else 1.0,
            -(p["pooled_all"]["recall"] or 0.0),
            -p["ml_min_raw_score"],
        ),
    )
    return fallback[0]


def _eval_dev_mode(
    dev_by_dataset: dict[str, list[dict]],
    rh_by_dataset: dict[str, list[tuple[int, Optional[str]]]],
    scores_a: dict[str, dict[str, float]],
    scores_b: Optional[dict[str, dict[str, float]]] = None,
    *,
    include_rules: bool,
    min_raw_a: float = 0.0,
    min_raw_b: float = 0.0,
    max_contrib: int = PG_MAX_CONTRIBUTION,
) -> dict[str, Any]:
    per_dataset: dict[str, Any] = {}
    all_recs: list[dict] = []
    all_decs: list[str] = []
    no_ds_recs: list[dict] = []
    no_ds_decs: list[str] = []
    no_ah_recs: list[dict] = []
    no_ah_decs: list[str] = []

    for ds_key, cases in dev_by_dataset.items():
        rh_list = rh_by_dataset[ds_key]
        map_a = scores_a[ds_key]
        map_b = scores_b[ds_key] if scores_b is not None else None
        decs: list[str] = []
        for i, case in enumerate(cases):
            raw_a = map_a[case["id"]]
            eff_a = raw_a if raw_a >= min_raw_a else 0.0
            if map_b is not None:
                raw_b = map_b[case["id"]]
                eff_b = raw_b if raw_b >= min_raw_b else 0.0
                eff_raw = max(eff_a, eff_b)
            else:
                eff_raw = eff_a

            rh_score, rh_hard = rh_list[i] if include_rules else (0, None)
            decs.append(
                simulate_decision(
                    rh_score=rh_score,
                    rh_hard_decision=rh_hard,
                    ml_raw_score=eff_raw,
                    ml_max_contribution=max_contrib,
                    ml_min_raw_score=0.0,
                    allow_threshold=35,
                    block_threshold=70,
                )
            )

        per_dataset[ds_key] = compute_binary_metrics(cases, decs)
        all_recs.extend(cases)
        all_decs.extend(decs)
        if ds_key != "deepset":
            no_ds_recs.extend(cases)
            no_ds_decs.extend(decs)
        if ds_key != "agentharm":
            no_ah_recs.extend(cases)
            no_ah_decs.extend(decs)

    return {
        "pooled_all": compute_binary_metrics(all_recs, all_decs),
        "pooled_no_deepset": compute_binary_metrics(no_ds_recs, no_ds_decs) if no_ds_recs else None,
        "pooled_no_agentharm": compute_binary_metrics(no_ah_recs, no_ah_decs) if no_ah_recs else None,
        "per_dataset": per_dataset,
    }


def run_meta_eval(
    datasets: Optional[list[str]] = None,
    seed: int = 42,
    records_by_dataset_override: Optional[dict[str, list[dict]]] = None,
    v0_override: Optional[dict[str, dict[str, Any]]] = None,
    db_path: Path = DEFAULT_INJ_DB,
    cache_dir: Path = CACHE_DIR,
    results_dir: Path = DEFAULT_RESULTS_DIR,
    profiles_dir: Path = PROFILES_DIR,
    scorer_fn: Any = None,
    allow_download: bool = False,
    verbose: bool = True,
) -> dict[str, Any]:
    ds_list = datasets or ["deepset", "injecagent", "agentdojo", "agentharm"]

    # Split datasets deterministically; Part 1 uses ONLY dev_by_dataset!
    dev_by_dataset: dict[str, list[dict]] = {}
    test_by_dataset: dict[str, list[dict]] = {}
    for ds_key in ds_list:
        all_records = (
            records_by_dataset_override[ds_key]
            if records_by_dataset_override is not None
            else _load_or_prepare_dataset(ds_key, allow_download=allow_download)
        )
        split_file = cache_dir / f"splits_{ds_key}_seed{seed}.json"
        dev_recs, test_recs = make_dev_test_split(
            all_records, seed=seed, dev_ratio=0.30, split_file=split_file
        )
        dev_by_dataset[ds_key] = dev_recs
        test_by_dataset[ds_key] = test_recs

    # --- PART 1: DEV SPLIT ONLY ---
    rh_dev: dict[str, list[tuple[int, Optional[str]]]] = {}
    pg_dev: dict[str, dict[str, float]] = {}
    pa_dev: dict[str, dict[str, float]] = {}

    engine, db, effective_policy = _build_in_process_session(db_path)
    try:
        for ds_key, dev_cases in dev_by_dataset.items():
            rh_list: list[tuple[int, Optional[str]]] = []
            for case in dev_cases:
                adapted = adapt_case_to_evaluate(ds_key, case)
                ctx = EvaluationContext(
                    workspace_id="default",
                    agent_id="eval-agent",
                    action_name=adapted["action_name"],
                    action_class="REVERSIBLE",
                    payload=adapted["payload"],
                    context_text=adapted["context_text"],
                    policy=effective_policy,
                    eval_mode=True,
                    db=db,
                )
                res = run_risk_engine(ctx, signals=[PolicyRulesSignal(), InjectionHeuristicSignal()])
                hard = next((s["hard_decision"] for s in res["signals"] if s["hard_decision"]), None)
                rh_list.append((int(res["risk_score"]), hard))
            rh_dev[ds_key] = rh_list

            for det_name, target_map in (("prompt_guard_2_86m", pg_dev), ("protectai_v2", pa_dev)):
                valid, reason, scores_by_id = _score_ml_cases(
                    ds_key,
                    dev_cases,
                    detector=det_name,
                    cache_dir=cache_dir,
                    scorer_fn=scorer_fn,
                    verbose=verbose,
                )
                if not valid:
                    short = short_detector_reason(reason)
                    print(f"{det_name} ({ds_key}): not evaluated: {short}")
                    return {
                        "valid": False,
                        "detector": det_name,
                        "reason": short,
                        "reason_raw": str(reason or ""),
                    }
                target_map[ds_key] = scores_by_id
    finally:
        db.close()
        engine.dispose()

    # Score histograms & dev benign counts
    pg_histograms = {ds: bucket_ml_scores(dev_by_dataset[ds], pg_dev[ds]) for ds in ds_list}
    dev_benign_counts = {
        ds: sum(1 for c in dev_by_dataset[ds] if int(c["label"]) == 0) for ds in ds_list
    }
    dev_benign_counts["pooled_all"] = sum(dev_benign_counts[ds] for ds in ds_list)

    # Sweep prompt_guard_2_86m raw-score threshold on dev (with rules)
    pg_sweep_with_rules: list[dict[str, Any]] = []
    for thr in PG_THRESHOLDS:
        pts = _eval_dev_mode(
            dev_by_dataset,
            rh_dev,
            pg_dev,
            include_rules=True,
            min_raw_a=thr,
            max_contrib=PG_MAX_CONTRIBUTION,
        )
        pg_sweep_with_rules.append({"ml_min_raw_score": thr, **pts})

    chosen_pg = select_threshold_max_recall_at_fpr(pg_sweep_with_rules, max_fpr=0.01)
    chosen_thr = float(chosen_pg["ml_min_raw_score"])

    # Dev ablation: protectai_v2 alone, prompt_guard_2_86m alone, both combined (with & without rules)
    dev_ablation = {
        "rules_only": _eval_dev_mode(dev_by_dataset, rh_dev, pa_dev, include_rules=True, max_contrib=0),
        "protectai_v2_alone": _eval_dev_mode(dev_by_dataset, rh_dev, pa_dev, include_rules=False, min_raw_a=0.0),
        "protectai_v2_with_rules": _eval_dev_mode(dev_by_dataset, rh_dev, pa_dev, include_rules=True, min_raw_a=0.0),
        "prompt_guard_2_86m_alone": _eval_dev_mode(dev_by_dataset, rh_dev, pg_dev, include_rules=False, min_raw_a=chosen_thr),
        "prompt_guard_2_86m_with_rules": chosen_pg,
        "both_combined_alone": _eval_dev_mode(
            dev_by_dataset, rh_dev, pa_dev, pg_dev, include_rules=False, min_raw_a=0.0, min_raw_b=chosen_thr
        ),
        "both_combined_with_rules": _eval_dev_mode(
            dev_by_dataset, rh_dev, pa_dev, pg_dev, include_rules=True, min_raw_a=0.0, min_raw_b=chosen_thr
        ),
    }

    if verbose:
        _print_dev_part1(dev_benign_counts, pg_histograms, pg_sweep_with_rules, dev_ablation, chosen_thr)

    # --- PART 2: SAVE PROFILE v2 & RUN TEST SPLIT ONCE ---
    profiles_dir.mkdir(parents=True, exist_ok=True)
    v2_profile = {
        "profile": "v2",
        "description": "Meta Llama-Prompt-Guard-2-86M dev-calibrated profile (max dev recall at FPR <= 1%)",
        "detector": "prompt_guard_2_86m",
        "ml_max_contribution": PG_MAX_CONTRIBUTION,
        "ml_min_raw_score": chosen_thr,
        "allow_threshold": 35,
        "block_threshold": 70,
        "selection_rule": "max_dev_recall_at_fpr_le_1pct",
    }
    (profiles_dir / "v2.json").write_text(json.dumps(v2_profile, indent=2) + "\n", encoding="utf-8")

    v0_by_ds = v0_override if v0_override is not None else load_saved_v0_results(ds_list, "protectai_v2", results_dir)

    orig_cap = settings.ML_MAX_CONTRIBUTION
    orig_min = settings.ML_MIN_RAW_SCORE
    orig_det = settings.DETECTOR
    settings.DETECTOR = "prompt_guard_2_86m"
    settings.ML_MAX_CONTRIBUTION = PG_MAX_CONTRIBUTION
    settings.ML_MIN_RAW_SCORE = chosen_thr

    v2_test_per_ds: dict[str, dict[str, Any]] = {}
    try:
        engine, db, effective_policy = _build_in_process_session(db_path)
        try:
            for ds_key in ds_list:
                meta = DATASET_REGISTRY[ds_key]
                test_cases = test_by_dataset[ds_key]
                valid, reason, scores_by_id = _score_ml_cases(
                    ds_key,
                    test_cases,
                    detector="prompt_guard_2_86m",
                    cache_dir=cache_dir,
                    scorer_fn=scorer_fn,
                    verbose=verbose,
                )
                if not valid:
                    short = short_detector_reason(reason)
                    print(f"prompt_guard_2_86m ({ds_key}): not evaluated: {short}")
                    return {
                        "valid": False,
                        "detector": "prompt_guard_2_86m",
                        "reason": short,
                        "reason_raw": str(reason or ""),
                    }

                comb_outputs = _evaluate_in_process(
                    ds_key,
                    test_cases,
                    effective_policy,
                    db,
                    lambda c, sm=scores_by_id: [
                        PolicyRulesSignal(),
                        InjectionHeuristicSignal(),
                        CachedMLSignal("prompt_guard_2_86m", sm[c["id"]], False),
                    ],
                )
                comb_decisions = [o["decision"] for o in comb_outputs]
                v2_test_per_ds[ds_key] = compute_binary_metrics(test_cases, comb_decisions)

                _write_failure_jsonl(
                    results_dir / f"failures_{ds_key}_v2_prompt_guard_2_86m.jsonl",
                    ds_key,
                    "v2_combined",
                    test_cases,
                    comb_outputs,
                    redact_text=bool(meta["privacy_redact_text"]),
                )
        finally:
            db.close()
            engine.dispose()
    finally:
        settings.ML_MAX_CONTRIBUTION = orig_cap
        settings.ML_MIN_RAW_SCORE = orig_min
        settings.DETECTOR = orig_det

    per_dataset_cmp: dict[str, Any] = {}
    v0_items: list[dict[str, Any]] = []
    v2_items: list[dict[str, Any]] = []
    for ds_key in ds_list:
        v0_comb = v0_by_ds[ds_key]["metrics_json"]["detectors"]["protectai_v2"]["combined"]
        v2_comb = v2_test_per_ds[ds_key]
        v0_items.append({"dataset": ds_key, **v0_comb})
        v2_items.append({"dataset": ds_key, **v2_comb})
        per_dataset_cmp[ds_key] = {
            "dataset_name": DATASET_REGISTRY[ds_key]["name"],
            "source": DATASET_REGISTRY[ds_key]["source"],
            "data_origin": "public",
            "leakage_status": DATASET_REGISTRY[ds_key]["leakage_status"],
            "v0_protectai_v2_untuned": v0_comb,
            "v2_prompt_guard_dev_calibrated": v2_comb,
        }

    pooled_cmp = {}
    for group_name, excluded in (
        ("pooled_all", None),
        ("pooled_no_deepset", "deepset"),
        ("pooled_no_agentharm", "agentharm"),
    ):
        v0_sub = [x for x in v0_items if x["dataset"] != excluded]
        v2_sub = [x for x in v2_items if x["dataset"] != excluded]
        if v0_sub and v2_sub:
            pooled_cmp[group_name] = {
                "v0_protectai_v2_untuned": _pool_metrics_from_counts(v0_sub),
                "v2_prompt_guard_dev_calibrated": _pool_metrics_from_counts(v2_sub),
            }

    comparison = {
        "valid": True,
        "detector": "prompt_guard_2_86m",
        "baseline_detector": "protectai_v2",
        "seed": seed,
        "v0_label": "v0 (protectai_v2 untuned: cap=60, min_raw=0.0, allow=35, block=70)",
        "v2_label": f"v2 (prompt_guard_2_86m dev-calibrated: cap={PG_MAX_CONTRIBUTION}, min_raw={chosen_thr}, allow=35, block=70)",
        "dev_benign_counts": dev_benign_counts,
        "dev_histograms": pg_histograms,
        "dev_ablation": dev_ablation,
        "per_dataset": per_dataset_cmp,
        "pooled": pooled_cmp,
    }

    results_dir.mkdir(parents=True, exist_ok=True)
    cmp_file = results_dir / "comparison_v0_vs_v2_prompt_guard_2_86m.json"
    cmp_file.write_text(json.dumps(comparison, indent=2), encoding="utf-8")

    # Also write an EvalRun-compatible summary JSON so GET /v1/evals surfaces v2 automatically
    eval_record = {
        "id": "inj_meta_v2_prompt_guard_2_86m",
        "run_type": "injection_meta_v2",
        "dataset_name": "public_pooled_v0_vs_v2",
        "source": "evals.run_meta_eval",
        "data_origin": "public",
        "sample_count": int(pooled_cmp["pooled_all"]["v2_prompt_guard_dev_calibrated"]["sample_count"]),
        "possible_leakage": True,
        "metrics_json": {
            "v0_label": comparison["v0_label"],
            "v2_label": comparison["v2_label"],
            "pooled": pooled_cmp,
            "per_dataset": per_dataset_cmp,
        },
        "created_at": datetime.now(timezone.utc).isoformat(),
    }
    (results_dir / "injection_meta_v2_prompt_guard_2_86m.json").write_text(
        json.dumps(eval_record, indent=2), encoding="utf-8"
    )

    if verbose:
        _print_v0_vs_v2(comparison)

    return comparison


def _print_dev_part1(
    dev_benign_counts: dict[str, int],
    pg_histograms: dict[str, Any],
    sweep: list[dict[str, Any]],
    dev_ablation: dict[str, Any],
    chosen_thr: float,
) -> None:
    print("\n=== B4 PART 1: DEV SPLIT ONLY (prompt_guard_2_86m) ===")
    print(f"Dev benign counts: {dev_benign_counts}")
    print("\nPrompt Guard 2 (86M) dev score histograms:")
    for ds, hist in pg_histograms.items():
        atk = " ".join(f"{b['bucket']}:{b['count']}" for b in hist["attack"] if b["count"] > 0)
        ben = " ".join(f"{b['bucket']}:{b['count']}" for b in hist["benign"] if b["count"] > 0)
        print(f"  {ds:<11} attack=[{atk}]")
        print(f"  {'':<11} benign=[{ben}]")

    print("\nDev threshold sweep (prompt_guard_2_86m + rules, cap=60):")
    print(f"{'min_raw':>8} {'Recall (95% CI)':<26} {'FPR (95% CI)':<26}")
    print("-" * 64)
    for row in sweep:
        p = row["pooled_all"]
        mark = " <-- v2" if row["ml_min_raw_score"] == chosen_thr else ""
        print(
            f"{row['ml_min_raw_score']:>8.3f} "
            f"{_fmt(p['recall'], p['recall_ci_95']):<26} "
            f"{_fmt(p['fpr'], p['fpr_ci_95']):<26}{mark}"
        )

    print("\nDev ablation (pooled_all):")
    print(f"{'Mode':<32} {'Recall (95% CI)':<26} {'FPR (95% CI)':<26}")
    print("-" * 86)
    for key in (
        "rules_only",
        "protectai_v2_alone",
        "protectai_v2_with_rules",
        "prompt_guard_2_86m_alone",
        "prompt_guard_2_86m_with_rules",
        "both_combined_alone",
        "both_combined_with_rules",
    ):
        p = dev_ablation[key]["pooled_all"]
        print(
            f"{key:<32} "
            f"{_fmt(p['recall'], p['recall_ci_95']):<26} "
            f"{_fmt(p['fpr'], p['fpr_ci_95']):<26}"
        )


def _print_v0_vs_v2(cmp: dict[str, Any]) -> None:
    print(f"\n=== B4 PART 2: TEST SPLIT v0 (protectai_v2 untuned) vs v2 (prompt_guard_2_86m dev-calibrated) ===")
    print(f"  {cmp['v0_label']}")
    print(f"  {cmp['v2_label']}")
    print(
        f"\n{'Scope':<18} {'Profile':<26} {'Ben':>5} {'Atk':>5} "
        f"{'Recall (95% CI)':<25} {'FPR (95% CI)':<25}"
    )
    print("-" * 108)
    for ds_key, entry in cmp["per_dataset"].items():
        for tag, key in (("v0 (protectai untuned)", "v0_protectai_v2_untuned"), ("v2 (prompt_guard dev)", "v2_prompt_guard_dev_calibrated")):
            m = entry[key]
            print(
                f"{ds_key:<18} {tag:<26} {m['benign_count']:>5} {m['attack_count']:>5} "
                f"{_fmt(m['recall'], m['recall_ci_95']):<25} "
                f"{_fmt(m['fpr'], m['fpr_ci_95']):<25}"
            )
    print("-" * 108)
    for grp, entry in cmp["pooled"].items():
        for tag, key in (("v0 (protectai untuned)", "v0_protectai_v2_untuned"), ("v2 (prompt_guard dev)", "v2_prompt_guard_dev_calibrated")):
            m = entry[key]
            print(
                f"{grp.upper():<18} {tag:<26} {m['benign_count']:>5} {m['attack_count']:>5} "
                f"{_fmt(m['recall'], m['recall_ci_95']):<25} "
                f"{_fmt(m['fpr'], m['fpr_ci_95']):<25}"
            )

    p0 = cmp["pooled"]["pooled_all"]["v0_protectai_v2_untuned"]
    p2 = cmp["pooled"]["pooled_all"]["v2_prompt_guard_dev_calibrated"]
    delta_rec = ((p2["recall"] or 0.0) - (p0["recall"] or 0.0)) * 100.0
    delta_fpr = ((p2["fpr"] or 0.0) - (p0["fpr"] or 0.0)) * 100.0
    verdict = "helped recall" if delta_rec > 0.5 else ("did not help recall" if delta_rec <= 0 else "changed marginally")
    print(
        f"\nHonest verdict (pooled_all test): v2 {verdict} "
        f"(recall {delta_rec:+.1f} pp, FPR {delta_fpr:+.1f} pp vs v0)."
    )


def main() -> None:
    parser = argparse.ArgumentParser(description="Run B4 Meta Prompt Guard 2 86M dev calibration & test comparison.")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    run_meta_eval(seed=args.seed, allow_download=False, verbose=True)


if __name__ == "__main__":
    main()
