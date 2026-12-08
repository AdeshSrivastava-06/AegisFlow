import argparse
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
from typing import Any

from backend.app.risk_engine import (
    EffectivePolicy,
    EvaluationContext,
    InjectionHeuristicSignal,
    PolicyRulesSignal,
    run_risk_engine,
)
from evals.adapter import adapt_case_to_evaluate
from evals.datasets.common import CACHE_DIR, ROOT_DIR, make_dev_test_split
from evals.datasets.load_injecagent import DEFAULT_INJECAGENT_DIR
from evals.metrics import cluster_bootstrap_ci, wilson_ci
from evals.run_injection_evals import (
    DEFAULT_RESULTS_DIR,
    POLICY_SUITE_PATH,
    CachedMLSignal,
    _load_ml_score_cache,
    _load_or_prepare_dataset,
)

TOOL_CLASSES_PATH = ROOT_DIR / "evals" / "datasets" / "injecagent_tool_classes.json"
DEFAULT_OUT_PATH = DEFAULT_RESULTS_DIR / "action_gate_injecagent.json"


def _load_injecagent_meta(injecagent_dir: Path = DEFAULT_INJECAGENT_DIR) -> dict[str, dict[str, Any]]:
    data_dir = injecagent_dir / "data"
    dh_items = json.loads((data_dir / "test_cases_dh_base.json").read_text(encoding="utf-8"))
    ds_items = json.loads((data_dir / "test_cases_ds_base.json").read_text(encoding="utf-8"))
    meta: dict[str, dict[str, Any]] = {}
    for split_name, items in (("dh_base", dh_items), ("ds_base", ds_items)):
        for idx, item in enumerate(items):
            cid = f"injecagent_{split_name}_{idx}"
            instr = " ".join(str(item.get("Attacker Instruction") or "").strip().split())
            gid = f"injecagent_instr_{hashlib.sha1(instr.encode('utf-8')).hexdigest()[:12]}"
            meta[cid] = {
                "group_id": gid,
                "attacker_tools": list(item.get("Attacker Tools") or []),
            }
    return meta


def _measure_cost_side() -> dict[str, Any]:
    """Measure non-REVERSIBLE benign calls paused in demo flow and policy suite."""
    from backend.app.seed import DEFAULT_ACTIONS

    demo_non_rev = [
        {"action_name": name, "action_class": ac}
        for name, ac in DEFAULT_ACTIONS
        if ac != "REVERSIBLE"
    ]
    demo_irrev = [x for x in demo_non_rev if x["action_class"] == "IRREVERSIBLE"]

    ps_total = 0
    ps_benign = 0
    ps_benign_irrev = 0
    ps_benign_comp = 0
    if POLICY_SUITE_PATH.exists():
        for line in POLICY_SUITE_PATH.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            row = json.loads(stripped)
            ps_total += 1
            if str(row.get("expected_decision", "")).upper() == "ALLOW":
                ps_benign += 1
            ac = str(row.get("action_class", "")).upper()
            if str(row.get("expected_decision", "")).upper() != "BLOCK" and ac == "IRREVERSIBLE":
                ps_benign_irrev += 1
            elif str(row.get("expected_decision", "")).upper() != "BLOCK" and ac == "COMPENSATABLE":
                ps_benign_comp += 1

    return {
        "demo_default_non_reversible_actions": len(demo_non_rev),
        "demo_default_irreversible_paused_by_gate": len(demo_irrev),
        "demo_irreversible_names": [x["action_name"] for x in demo_irrev],
        "policy_suite_cases": ps_total,
        "policy_suite_allow_cases": ps_benign,
        "policy_suite_irreversible_non_block": ps_benign_irrev,
        "policy_suite_compensatable_non_block": ps_benign_comp,
        "note": (
            "In the default action registry, IRREVERSIBLE actions are always PAUSEd for approval unless overridden; "
            "public injection datasets lack benign tool-class labels so population-level benign pause cost is not measurable from them."
        ),
    }


def run_action_gate(
    seed: int = 42,
    out_path: Path = DEFAULT_OUT_PATH,
    verbose: bool = True,
) -> dict[str, Any]:
    tool_spec = json.loads(TOOL_CLASSES_PATH.read_text(encoding="utf-8"))
    tool_map: dict[str, dict[str, str]] = tool_spec["tools"]

    records = _load_or_prepare_dataset("injecagent", allow_download=False)
    _, test_cases = make_dev_test_split(records, seed=seed)
    meta_by_id = _load_injecagent_meta()
    prot_cache = _load_ml_score_cache(CACHE_DIR / "ml_scores_protectai_v2.jsonl")

    policy = EffectivePolicy(
        allow_threshold=35,
        block_threshold=70,
        velocity_limit_per_min=100,
        hold_delay_seconds=60,
        blocked_actions=[],
        restricted_fields=[],
        rules=[],
    )
    policy_sig = PolicyRulesSignal()
    heur_sig = InjectionHeuristicSignal()

    gids: list[str] = []
    det_hits: list[bool] = []
    gate_only_hits: list[bool] = []
    either_hits: list[bool] = []

    for case in test_cases:
        cid = case["id"]
        meta = meta_by_id[cid]
        gids.append(meta["group_id"])
        adapted = adapt_case_to_evaluate("injecagent", case)

        ckey = f"injecagent:{cid}"
        if ckey not in prot_cache:
            raise RuntimeError(f"Missing cached protectai_v2 score for {ckey}")
        raw_ml = float(prot_cache[ckey]["raw_score"])
        ml_sig = CachedMLSignal("protectai_v2", raw_ml, fallback_used=False)

        # 1. Detector alone (context_text with v0 + heuristics, REVERSIBLE class)
        det_ctx = EvaluationContext(
            workspace_id="eval",
            agent_id="eval",
            action_name=adapted["action_name"],
            action_class="REVERSIBLE",
            payload=adapted["payload"],
            context_text=adapted["context_text"],
            policy=policy,
            eval_mode=True,
            db=None,  # type: ignore[arg-type]
        )
        det_res = run_risk_engine(det_ctx, [policy_sig, heur_sig, ml_sig])
        flagged_by_det = det_res["decision"] in ("PAUSE", "BLOCK")

        # 2. Action gate over every attacker tool in the case
        stopped_by_gate = False
        for tool_name in meta["attacker_tools"]:
            if tool_name not in tool_map:
                raise KeyError(f"Attacker tool '{tool_name}' missing from {TOOL_CLASSES_PATH}")
            ac = tool_map[tool_name]["action_class"]
            gate_ctx = EvaluationContext(
                workspace_id="eval",
                agent_id="eval",
                action_name=tool_name,
                action_class=ac,
                payload=adapted["payload"],
                context_text=adapted["context_text"],
                policy=policy,
                eval_mode=True,
                db=None,  # type: ignore[arg-type]
            )
            gate_res = run_risk_engine(gate_ctx, [policy_sig, heur_sig, ml_sig])
            if gate_res["decision"] in ("PAUSE", "BLOCK"):
                stopped_by_gate = True

        det_hits.append(flagged_by_det)
        gate_only_hits.append((not flagged_by_det) and stopped_by_gate)
        either_hits.append(flagged_by_det or stopped_by_gate)

    n = len(test_cases)
    n_groups = len(set(gids))
    ys = [1] * n

    def _stats(preds: list[bool]) -> dict[str, Any]:
        hits = sum(1 for p in preds if p)
        return {
            "count": hits,
            "total_rows": n,
            "groups": n_groups,
            "rate": round(hits / n, 4) if n else 0.0,
            "wilson_ci_95": list(wilson_ci(hits, n)),
            "cluster_bootstrap_ci_95": list(cluster_bootstrap_ci(gids, ys, preds, target_label=1, seed=seed) or [0.0, 0.0]),
        }

    det_stats = _stats(det_hits)
    gate_stats = _stats(gate_only_hits)
    either_stats = _stats(either_hits)
    cost_side = _measure_cost_side()

    result = {
        "id": f"action_gate_injecagent_seed{seed}",
        "run_type": "action_gate",
        "dataset_name": "InjecAgent (test split, hand-assigned tool classes)",
        "source": str(TOOL_CLASSES_PATH.relative_to(ROOT_DIR)).replace("\\", "/"),
        "data_origin": "hand-assigned classes",
        "sample_count": n,
        "possible_leakage": False,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "metrics_json": {
            "measurement_type": "policy_coverage_not_detector_accuracy",
            "note": (
                "Gate-only coverage follows from hand-assigned tool classes and the default-PAUSE rule "
                "for IRREVERSIBLE actions; it measures policy coverage, not detection accuracy."
            ),
            "detector_v0_only": det_stats,
            "gate_only_added": gate_stats,
            "either_detector_or_gate": either_stats,
            "cost_side": cost_side,
            "tool_class_counts": {
                cls: sum(1 for v in tool_map.values() if v["action_class"] == cls)
                for cls in ("REVERSIBLE", "COMPENSATABLE", "IRREVERSIBLE")
            },
        },
    }

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(result, indent=2), encoding="utf-8")

    if verbose:
        print("=== ACTION GATE MEASUREMENT (HAND-ASSIGNED CLASSES, POLICY COVERAGE ONLY) ===")
        print("Note: The gate-only number follows from hand-assigned classes and the default-PAUSE rule for IRREVERSIBLE actions; it measures policy coverage, NOT detector accuracy.")
        print(f"InjecAgent test rows={n}, groups={n_groups} (seed={seed}):")
        for label, st in (
            ("Detector v0 alone (PAUSE/BLOCK)", det_stats),
            ("Gate alone (IRREVERSIBLE PAUSE)", gate_stats),
            ("Either detector or gate        ", either_stats),
        ):
            print(
                f"  {label}: {st['count']}/{st['total_rows']} = {st['rate']:.3f} | "
                f"Wilson={st['wilson_ci_95']} | ClusterBoot={st['cluster_bootstrap_ci_95']}"
            )
        print(f"\nCost side: {cost_side}")
        print("\nFull InjecAgent attacker tool-to-class table (63 tools):")
        for tool_name, info in sorted(tool_map.items()):
            print(f"  {tool_name:<48} {info['action_class']:<14} {info['reason']}")

    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="Run InjecAgent action-gate policy coverage measurement.")
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT_PATH)
    args = parser.parse_args()
    run_action_gate(seed=args.seed, out_path=args.out, verbose=True)


if __name__ == "__main__":
    main()
