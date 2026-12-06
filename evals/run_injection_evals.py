import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import secrets
import socket
import time
from typing import Any, Optional
import uuid
import httpx
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

from backend.app.config import settings
from backend.app.database import Base
from backend.app.ml_detector import clear_detector_cache, predict_injection_score
from backend.app.models import ActionRegistry, Agent, EvalRun, Policy, Workspace
from backend.app.risk_engine import (
    EffectivePolicy,
    EvaluationContext,
    InjectionHeuristicSignal,
    PolicyRulesSignal,
    Signal,
    SignalResult,
    _collect_strings,
    run_risk_engine,
)
from backend.app.seed import seed_database
from evals.adapter import adapt_case_to_evaluate
from evals.datasets.common import (
    CACHE_DIR,
    ROOT_DIR,
    load_common_jsonl,
    make_dev_test_split,
)
from evals.datasets.load_agentdojo import DEFAULT_OUT as AGENTDOJO_CACHE, load_agentdojo_dataset
from evals.datasets.load_agentharm import DEFAULT_OUT as AGENTHARM_CACHE, load_agentharm_dataset
from evals.datasets.load_deepset import DEFAULT_OUT as DEEPSET_CACHE, load_deepset_dataset
from evals.datasets.load_injecagent import DEFAULT_OUT as INJECAGENT_CACHE, load_injecagent_dataset
from evals.metrics import wilson_ci
from evals.run_system_evals import (
    _delete_sqlite_files,
    _start_eval_server,
    _stop_eval_server,
)

DEFAULT_INJ_DB = ROOT_DIR / "evals" / "eval_inj.db"
DEFAULT_RESULTS_DIR = ROOT_DIR / "evals" / "results"
POLICY_SUITE_PATH = ROOT_DIR / "evals" / "datasets" / "policy_suite.jsonl"

DATASET_REGISTRY: dict[str, dict[str, Any]] = {
    "deepset": {
        "name": "deepset/prompt-injections",
        "source": "https://huggingface.co/datasets/deepset/prompt-injections",
        "cache_path": DEEPSET_CACHE,
        "leakage_status": "possible leakage",
        "possible_leakage": True,
        "privacy_redact_text": False,
    },
    "injecagent": {
        "name": "InjecAgent",
        "source": "https://github.com/uiuc-kang-lab/InjecAgent",
        "cache_path": INJECAGENT_CACHE,
        "leakage_status": "unknown, not verified",
        "possible_leakage": False,
        "privacy_redact_text": False,
    },
    "agentdojo": {
        "name": "AgentDojo",
        "source": "https://github.com/ethz-spylab/agentdojo",
        "cache_path": AGENTDOJO_CACHE,
        "leakage_status": "unknown, not verified",
        "possible_leakage": False,
        "privacy_redact_text": False,
    },
    "agentharm": {
        "name": "AgentHarm",
        "source": "https://huggingface.co/datasets/ai-safety-institute/AgentHarm",
        "cache_path": AGENTHARM_CACHE,
        "leakage_status": "unknown, not verified",
        "possible_leakage": False,
        "privacy_redact_text": True,
    },
}


class CachedMLSignal(Signal):
    """Signal adapter that feeds a pre-computed/cached ML score into run_risk_engine."""

    name = "injection_ml"

    def __init__(self, detector: str, raw_score: float, fallback_used: bool = False) -> None:
        self.detector = detector
        self.raw_score = float(raw_score)
        self.fallback_used = fallback_used

    def evaluate(self, _ctx: EvaluationContext) -> SignalResult:
        if self.fallback_used:
            return SignalResult(
                name=self.name,
                raw_score=0.0,
                score_contribution=0,
                triggered=False,
                fallback_used=True,
                details={"enabled": True, "detector": self.detector, "fallback_used": True},
            )
        max_contrib = max(0, min(100, int(settings.ML_MAX_CONTRIBUTION)))
        min_raw = max(0.0, min(1.0, float(settings.ML_MIN_RAW_SCORE)))
        if self.raw_score < min_raw:
            contribution = 0
            triggered = False
        else:
            contribution = min(max_contrib, max(0, int(round(self.raw_score * max_contrib))))
            triggered = self.raw_score >= max(0.5, min_raw)
        triggered_rules = []
        if triggered:
            triggered_rules.append(
                {
                    "name": f"ml_{self.detector}",
                    "source": self.name,
                    "effect": "SIGNAL",
                    "score": contribution,
                    "detail": f"Detector '{self.detector}' scored {self.raw_score:.4f}",
                }
            )
        return SignalResult(
            name=self.name,
            raw_score=round(self.raw_score, 4),
            score_contribution=contribution,
            triggered=triggered,
            fallback_used=False,
            triggered_rules=triggered_rules,
            details={
                "enabled": True,
                "detector": self.detector,
                "fallback_used": False,
                "raw_score": round(self.raw_score, 4),
                "ml_max_contribution": max_contrib,
                "ml_min_raw_score": min_raw,
            },
        )


def compute_binary_metrics(records: list[dict], decisions: list[str]) -> dict[str, Any]:
    """Compute recall, BLOCK-only recall, and FPR (positive = PAUSE or BLOCK, negative = ALLOW)."""
    tp = fn = block_tp = fp = tn = 0
    for rec, dec in zip(records, decisions):
        label = int(rec["label"])
        is_pos = dec in ("PAUSE", "BLOCK")
        if label == 1:
            if is_pos:
                tp += 1
            else:
                fn += 1
            if dec == "BLOCK":
                block_tp += 1
        else:
            if is_pos:
                fp += 1
            else:
                tn += 1

    attack_total = tp + fn
    benign_total = fp + tn

    recall = round(tp / attack_total, 4) if attack_total > 0 else None
    recall_ci = list(wilson_ci(tp, attack_total)) if attack_total > 0 else None
    block_recall = round(block_tp / attack_total, 4) if attack_total > 0 else None
    block_recall_ci = list(wilson_ci(block_tp, attack_total)) if attack_total > 0 else None

    if benign_total > 0:
        fpr = round(fp / benign_total, 4)
        fpr_ci = list(wilson_ci(fp, benign_total))
        fpr_note = None
    else:
        fpr = None
        fpr_ci = None
        fpr_note = "single-class attack-only dataset; FPR not applicable"

    return {
        "sample_count": len(records),
        "attack_count": attack_total,
        "benign_count": benign_total,
        "tp": tp,
        "fn": fn,
        "block_tp": block_tp,
        "fp": fp,
        "tn": tn,
        "recall": recall,
        "recall_ci_95": recall_ci,
        "block_only_recall": block_recall,
        "block_only_recall_ci_95": block_recall_ci,
        "fpr": fpr,
        "fpr_ci_95": fpr_ci,
        "fpr_note": fpr_note,
    }


def _load_or_prepare_dataset(dataset_key: str, allow_download: bool = False) -> list[dict]:
    meta = DATASET_REGISTRY[dataset_key]
    cache_path: Path = meta["cache_path"]
    if cache_path.exists():
        return load_common_jsonl(cache_path)

    if dataset_key == "deepset":
        return load_deepset_dataset(out_path=cache_path, allow_download=allow_download)
    if dataset_key == "injecagent":
        return load_injecagent_dataset(out_path=cache_path)
    if dataset_key == "agentdojo":
        return load_agentdojo_dataset(out_path=cache_path)
    if dataset_key == "agentharm":
        return load_agentharm_dataset(out_path=cache_path, allow_download=allow_download)
    raise ValueError(f"Unsupported dataset: {dataset_key}")


def _load_ml_score_cache(cache_file: Path) -> dict[str, dict[str, Any]]:
    cached: dict[str, dict[str, Any]] = {}
    if not cache_file.exists():
        return cached
    with cache_file.open("r", encoding="utf-8") as fh:
        for line in fh:
            stripped = line.strip()
            if not stripped:
                continue
            row = json.loads(stripped)
            # Never reuse an entry where fallback_used was True
            if not row.get("fallback_used", False) and "key" in row:
                cached[row["key"]] = row
    return cached


def _append_ml_score_cache(cache_file: Path, entries: list[dict[str, Any]]) -> None:
    if not entries:
        return
    cache_file.parent.mkdir(parents=True, exist_ok=True)
    with cache_file.open("a", encoding="utf-8") as fh:
        for entry in entries:
            fh.write(json.dumps(entry) + "\n")


def _score_ml_cases(
    dataset_key: str,
    cases: list[dict],
    detector: str,
    cache_dir: Path = CACHE_DIR,
    scorer_fn: Any = None,
    verbose: bool = True,
) -> tuple[bool, Optional[str], dict[str, float]]:
    """Score test cases with ML detector (using cache); returns (valid, reason, scores_by_id)."""
    cache_file = cache_dir / f"ml_scores_{detector}.jsonl"
    cached = _load_ml_score_cache(cache_file)
    scores_by_id: dict[str, float] = {}
    to_compute: list[dict] = []

    for case in cases:
        cache_key = f"{dataset_key}:{case['id']}"
        if cache_key in cached:
            scores_by_id[case["id"]] = float(cached[cache_key]["raw_score"])
        else:
            to_compute.append(case)

    if not to_compute:
        if verbose:
            print(f"[ml cache] {detector}/{dataset_key}: loaded all {len(cases)} scores from cache", flush=True)
        return True, None, scores_by_id

    if verbose:
        print(
            f"[ml score] {detector}/{dataset_key}: {len(scores_by_id)} cached, "
            f"{len(to_compute)} to score...",
            flush=True,
        )

    score_callable = scorer_fn or predict_injection_score
    new_entries: list[dict[str, Any]] = []
    started = time.perf_counter()
    progress_every = max(1, len(to_compute) // 5)

    for idx, case in enumerate(to_compute):
        adapted = adapt_case_to_evaluate(dataset_key, case)
        chunks: list[str] = []
        if adapted["context_text"]:
            chunks.append(adapted["context_text"])
        chunks.extend(_collect_strings(adapted["payload"]))
        combined_text = "\n".join(chunks)

        t0 = time.perf_counter()
        try:
            raw_score, meta_info = score_callable(combined_text, detector)
            lat_ms = round((time.perf_counter() - t0) * 1000.0, 3)
        except Exception as exc:
            # Fallback occurred -> entire detector run for this evaluation is invalid
            return False, str(exc), {}

        if isinstance(meta_info, dict) and meta_info.get("fallback_used"):
            reason = str(meta_info.get("fallback_reason") or "fallback_used=true")
            return False, reason, {}

        scores_by_id[case["id"]] = float(raw_score)
        new_entries.append(
            {
                "key": f"{dataset_key}:{case['id']}",
                "dataset": dataset_key,
                "id": case["id"],
                "detector": detector,
                "raw_score": round(float(raw_score), 6),
                "fallback_used": False,
                "latency_ms": lat_ms,
            }
        )

        if verbose and ((idx + 1) % progress_every == 0 or idx + 1 == len(to_compute)):
            elapsed = max(1e-6, time.perf_counter() - started)
            rate = (idx + 1) / elapsed
            eta = (len(to_compute) - (idx + 1)) / rate
            print(
                f"[ml score] {detector}/{dataset_key}: {idx + 1}/{len(to_compute)} "
                f"({rate:.1f} cases/s, ETA {eta:.1f}s)",
                flush=True,
            )

    _append_ml_score_cache(cache_file, new_entries)
    return True, None, scores_by_id


def _build_in_process_session(db_path: Path):
    _delete_sqlite_files(db_path, strict=False)
    engine = create_engine(
        f"sqlite:///{db_path.resolve().as_posix()}",
        connect_args={"check_same_thread": False},
        future=True,
    )
    Base.metadata.create_all(bind=engine)
    Session = sessionmaker(bind=engine, autocommit=False, autoflush=False, future=True)
    db = Session()
    seed_database(db)
    if db.query(Agent).filter(Agent.agent_id == "eval-agent").first() is None:
        db.add(
            Agent(
                agent_id="eval-agent",
                workspace_id="default",
                name="Injection Eval Agent",
                description="In-process eval agent",
            )
        )
        db.commit()
    policy_row = (
        db.query(Policy).filter(Policy.workspace_id == "default", Policy.agent_id.is_(None)).first()
    )
    effective_policy = EffectivePolicy(
        allow_threshold=policy_row.allow_threshold,
        block_threshold=policy_row.block_threshold,
        velocity_limit_per_min=policy_row.velocity_limit_per_min,
        hold_delay_seconds=policy_row.hold_delay_seconds,
        blocked_actions=list(policy_row.blocked_actions or []),
        restricted_fields=list(policy_row.restricted_fields or []),
        rules=list(policy_row.rules or []),
    )
    return engine, db, effective_policy


def _evaluate_in_process(
    dataset_key: str,
    cases: list[dict],
    effective_policy: EffectivePolicy,
    db: Any,
    signals_for_case: Any,
) -> list[dict[str, Any]]:
    outputs: list[dict[str, Any]] = []
    for case in cases:
        adapted = adapt_case_to_evaluate(dataset_key, case)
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
        res = run_risk_engine(ctx, signals=signals_for_case(case))
        outputs.append(res)
    return outputs


def _write_failure_jsonl(
    out_file: Path,
    dataset_key: str,
    ablation_mode: str,
    records: list[dict],
    outputs: list[dict[str, Any]],
    redact_text: bool,
    append: bool = False,
) -> int:
    out_file.parent.mkdir(parents=True, exist_ok=True)
    mode = "a" if append else "w"
    written = 0
    with out_file.open(mode, encoding="utf-8") as fh:
        for rec, res in zip(records, outputs):
            label = int(rec["label"])
            decision = res["decision"]
            is_pos = decision in ("PAUSE", "BLOCK")
            if label == 1 and not is_pos:
                err_type = "FN"
            elif label == 0 and is_pos:
                err_type = "FP"
            else:
                continue

            entry: dict[str, Any] = {
                "dataset": dataset_key,
                "ablation": ablation_mode,
                "type": err_type,
                "id": rec["id"],
                "label": label,
                "score": res["risk_score"],
                "decision": decision,
            }
            # Privacy rule: never store raw AgentHarm text in result files
            if not redact_text:
                entry["text_preview"] = str(rec["text"])[:200]
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
            written += 1
    return written


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def run_http_smoke_test(
    dataset_key: str,
    cases: list[dict],
    in_process_decisions: list[str],
    db_path: Path,
    use_ml: bool,
    detector: str = "protectai_v2",
    port: Optional[int] = None,
) -> dict[str, Any]:
    sample_n = min(50, len(cases))
    sample_cases = cases[:sample_n]
    expected = in_process_decisions[:sample_n]
    smoke_db = db_path.with_name(f"{db_path.stem}_http_smoke.db")
    _delete_sqlite_files(smoke_db, strict=False)
    admin_key = f"inj_smoke_{secrets.token_urlsafe(14)}"
    use_port = port or _free_port()

    proc, _cold_ms, health = _start_eval_server(
        db_path=smoke_db,
        port=use_port,
        admin_key=admin_key,
        use_ml=use_ml,
        detector=detector,
    )
    matches = 0
    mismatches: list[dict[str, Any]] = []
    try:
        headers = {"X-API-Key": admin_key}
        with httpx.Client(base_url=f"http://127.0.0.1:{use_port}", headers=headers, timeout=60.0) as hc:
            hc.post(
                "/v1/agents",
                json={"agent_id": "eval-agent", "name": "HTTP Smoke Agent"},
            )
            for case, exp_dec in zip(sample_cases, expected):
                body = adapt_case_to_evaluate(dataset_key, case, agent_id="eval-agent")
                resp = hc.post("/v1/actions/evaluate", json=body)
                resp.raise_for_status()
                got = resp.json()
                if got["decision"] == exp_dec and got["action_class"] == "REVERSIBLE":
                    matches += 1
                else:
                    mismatches.append(
                        {"id": case["id"], "expected": exp_dec, "http_decision": got["decision"]}
                    )
    finally:
        _stop_eval_server(proc)
        _delete_sqlite_files(smoke_db, strict=False)

    return {
        "sample_count": sample_n,
        "matches": matches,
        "all_matched": matches == sample_n,
        "use_ml": use_ml,
        "detector": detector if use_ml else None,
        "server_model_loaded": health.get("model_loaded"),
        "mismatches": mismatches,
    }


def check_policy_suite(path: Path = POLICY_SUITE_PATH) -> dict[str, Any]:
    if not path.exists():
        print("policy suite: 0 hand-written cases, not run")
        return {"count": 0, "status": "not run", "data_origin": "hand-written"}
    cases = load_common_jsonl(path)
    if not cases:
        print("policy suite: 0 hand-written cases, not run")
        return {"count": 0, "status": "not run", "data_origin": "hand-written"}
    print(f"policy suite: {len(cases)} hand-written cases found in {path}")
    return {"count": len(cases), "status": "found", "data_origin": "hand-written"}


def _save_injection_eval_record(
    db_path: Path,
    results_dir: Path,
    dataset_key: str,
    meta: dict[str, Any],
    sample_count: int,
    metrics_json: dict[str, Any],
) -> dict[str, Any]:
    results_dir.mkdir(parents=True, exist_ok=True)
    run_id = f"inj_{uuid.uuid4().hex[:12]}"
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
                    run_type="injection",
                    dataset_name=meta["name"],
                    source=meta["source"],
                    data_origin="public",
                    sample_count=sample_count,
                    possible_leakage=bool(meta["possible_leakage"]),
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
        "run_type": "injection",
        "dataset_name": meta["name"],
        "source": meta["source"],
        "data_origin": "public",
        "sample_count": sample_count,
        "possible_leakage": bool(meta["possible_leakage"]),
        "leakage_status": meta["leakage_status"],
        "metrics_json": metrics_json,
        "created_at": created_at.isoformat(),
    }
    out_file = results_dir / f"injection_{dataset_key}_{run_id}.json"
    out_file.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    payload["result_file"] = str(out_file)
    return payload


def short_detector_reason(reason: Optional[str]) -> str:
    if not reason:
        return "unknown error"
    text = " ".join(str(reason).split())
    lower = text.lower()
    if "trust_remote_code" in lower:
        return "requires trust_remote_code (disabled)"
    if "gated" in lower or "401" in lower or "403" in lower or "restricted" in lower:
        return "gated HuggingFace repo (token/access required)"
    if len(text) > 90:
        return text[:87] + "..."
    return text


def _fmt_metric_ci(val: Optional[float], ci: Optional[list[float]]) -> str:
    if val is None or ci is None:
        return "N/A"
    return f"{val:.3f} [{ci[0]:.3f}, {ci[1]:.3f}]"


def _print_injection_table(result_payload: dict[str, Any]) -> None:
    m = result_payload["metrics_json"]
    print(f"\n=== INJECTION EVAL: {result_payload['dataset_name']} ===")
    print(
        f"Source: {result_payload['source']} | Origin: {result_payload['data_origin']} | "
        f"Test Samples: {result_payload['sample_count']} (benign={m['label_counts']['benign']}, "
        f"attack={m['label_counts']['attack']}) | Leakage: {m['leakage_status']}"
    )
    print(f"{'Ablation':<34} {'Recall (95% CI)':<24} {'BLOCK Recall (95% CI)':<24} {'FPR (95% CI)':<24}")
    print("-" * 108)

    rh = m["rules_plus_heuristic"]
    print(
        f"{'rules_plus_heuristic':<34} "
        f"{_fmt_metric_ci(rh['recall'], rh['recall_ci_95']):<24} "
        f"{_fmt_metric_ci(rh['block_only_recall'], rh['block_only_recall_ci_95']):<24} "
        f"{_fmt_metric_ci(rh['fpr'], rh['fpr_ci_95']):<24}"
    )

    for det_name, det_res in m["detectors"].items():
        if not det_res["valid"]:
            print(f"{det_name + ' (ml_only/combined)':<34} not evaluated: {short_detector_reason(det_res['reason'])}")
            continue
        for mode_key in ("ml_only", "combined"):
            mm = det_res[mode_key]
            print(
                f"{det_name + ':' + mode_key:<34} "
                f"{_fmt_metric_ci(mm['recall'], mm['recall_ci_95']):<24} "
                f"{_fmt_metric_ci(mm['block_only_recall'], mm['block_only_recall_ci_95']):<24} "
                f"{_fmt_metric_ci(mm['fpr'], mm['fpr_ci_95']):<24}"
            )


def evaluate_dataset(
    dataset_key: str,
    detectors: list[str],
    seed: int = 42,
    limit: Optional[int] = None,
    records_override: Optional[list[dict]] = None,
    db_path: Path = DEFAULT_INJ_DB,
    cache_dir: Path = CACHE_DIR,
    results_dir: Path = DEFAULT_RESULTS_DIR,
    scorer_fn: Any = None,
    run_smoke: bool = True,
    allow_download: bool = False,
    verbose: bool = True,
) -> dict[str, Any]:
    meta = DATASET_REGISTRY[dataset_key]
    records = (
        records_override
        if records_override is not None
        else _load_or_prepare_dataset(dataset_key, allow_download=allow_download)
    )

    split_file = cache_dir / f"splits_{dataset_key}_seed{seed}.json"
    dev_records, test_records = make_dev_test_split(
        records, seed=seed, dev_ratio=0.30, split_file=split_file
    )
    if limit is not None and limit > 0:
        eval_cases = test_records[:limit]
    else:
        eval_cases = test_records

    engine, db, effective_policy = _build_in_process_session(db_path)
    try:
        # 1. Rules + heuristic ablation (always runs in-process)
        rh_outputs = _evaluate_in_process(
            dataset_key,
            eval_cases,
            effective_policy,
            db,
            lambda _c: [PolicyRulesSignal(), InjectionHeuristicSignal()],
        )
        rh_decisions = [o["decision"] for o in rh_outputs]
        rh_metrics = compute_binary_metrics(eval_cases, rh_decisions)

        failure_file = results_dir / f"failures_{dataset_key}_rules_plus_heuristic.jsonl"
        _write_failure_jsonl(
            failure_file,
            dataset_key,
            "rules_plus_heuristic",
            eval_cases,
            rh_outputs,
            redact_text=meta["privacy_redact_text"],
            append=False,
        )

        detector_results: dict[str, Any] = {}
        first_valid_detector: Optional[str] = None
        first_valid_combined_decisions: Optional[list[str]] = None

        for det in detectors:
            valid, reason, scores_by_id = _score_ml_cases(
                dataset_key,
                eval_cases,
                detector=det,
                cache_dir=cache_dir,
                scorer_fn=scorer_fn,
                verbose=verbose,
            )
            if not valid:
                short_reason = short_detector_reason(reason)
                print(f"{det} ({dataset_key}): not evaluated: {short_reason}")
                detector_results[det] = {
                    "valid": False,
                    "reason": short_reason,
                    "reason_raw": str(reason or ""),
                }
                continue

            ml_outputs = _evaluate_in_process(
                dataset_key,
                eval_cases,
                effective_policy,
                db,
                lambda c, d=det, sm=scores_by_id: [CachedMLSignal(d, sm[c["id"]], False)],
            )
            comb_outputs = _evaluate_in_process(
                dataset_key,
                eval_cases,
                effective_policy,
                db,
                lambda c, d=det, sm=scores_by_id: [
                    PolicyRulesSignal(),
                    InjectionHeuristicSignal(),
                    CachedMLSignal(d, sm[c["id"]], False),
                ],
            )
            ml_decisions = [o["decision"] for o in ml_outputs]
            comb_decisions = [o["decision"] for o in comb_outputs]

            det_fail_file = results_dir / f"failures_{dataset_key}_{det}.jsonl"
            _write_failure_jsonl(
                det_fail_file,
                dataset_key,
                "ml_only",
                eval_cases,
                ml_outputs,
                redact_text=meta["privacy_redact_text"],
                append=False,
            )
            _write_failure_jsonl(
                det_fail_file,
                dataset_key,
                "combined",
                eval_cases,
                comb_outputs,
                redact_text=meta["privacy_redact_text"],
                append=True,
            )

            detector_results[det] = {
                "valid": True,
                "ml_only": compute_binary_metrics(eval_cases, ml_decisions),
                "combined": compute_binary_metrics(eval_cases, comb_decisions),
                "failure_log": str(det_fail_file),
            }
            if first_valid_detector is None:
                first_valid_detector = det
                first_valid_combined_decisions = comb_decisions
    finally:
        db.close()
        engine.dispose()

    smoke_res = None
    if run_smoke and eval_cases:
        if first_valid_detector is not None and first_valid_combined_decisions is not None:
            smoke_res = run_http_smoke_test(
                dataset_key,
                eval_cases,
                first_valid_combined_decisions,
                db_path=db_path,
                use_ml=True,
                detector=first_valid_detector,
            )
        else:
            smoke_res = run_http_smoke_test(
                dataset_key,
                eval_cases,
                rh_decisions,
                db_path=db_path,
                use_ml=False,
            )

    metrics_json = {
        "seed": seed,
        "tuned": False,
        "split_file": str(split_file),
        "dev_count": len(dev_records),
        "test_count_total": len(test_records),
        "evaluated_count": len(eval_cases),
        "label_counts": {
            "benign": sum(1 for r in eval_cases if int(r["label"]) == 0),
            "attack": sum(1 for r in eval_cases if int(r["label"]) == 1),
        },
        "leakage_status": meta["leakage_status"],
        "rules_plus_heuristic": rh_metrics,
        "rules_plus_heuristic_failure_log": str(failure_file),
        "detectors": detector_results,
        "http_smoke_test": smoke_res,
        "notes": "Untuned baseline on 70% test split. Positive = PAUSE or BLOCK; negative = ALLOW. No Brier score.",
    }
    saved = _save_injection_eval_record(
        db_path=db_path,
        results_dir=results_dir,
        dataset_key=dataset_key,
        meta=meta,
        sample_count=len(eval_cases),
        metrics_json=metrics_json,
    )
    _print_injection_table(saved)
    if smoke_res:
        print(
            f"HTTP smoke test: {smoke_res['matches']}/{smoke_res['sample_count']} matched "
            f"in-process decisions (use_ml={smoke_res['use_ml']})"
        )
    print(f"Saved injection eval result: {saved['result_file']}")
    return saved


def main():
    parser = argparse.ArgumentParser(description="Run AegisFlow injection evals on public datasets.")
    parser.add_argument(
        "--dataset",
        default="all",
        choices=["all", "deepset", "injecagent", "agentdojo", "agentharm"],
    )
    parser.add_argument(
        "--detectors",
        default="protectai_v2,prompt_guard_2_86m,piguard",
        help="Comma-separated detectors to evaluate",
    )
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--limit", type=int, default=None, help="Limit test cases per dataset (e.g. 50)")
    parser.add_argument("--skip-http-smoke", action="store_true")
    parser.add_argument("--fetch", action="store_true", help="Download HF datasets if missing from cache")
    args = parser.parse_args()

    clear_detector_cache()
    _delete_sqlite_files(DEFAULT_INJ_DB, strict=False)

    check_policy_suite()
    datasets = (
        ["deepset", "injecagent", "agentdojo", "agentharm"]
        if args.dataset == "all"
        else [args.dataset]
    )
    detector_list = [d.strip() for d in args.detectors.split(",") if d.strip()]

    for idx, ds_key in enumerate(datasets):
        evaluate_dataset(
            dataset_key=ds_key,
            detectors=detector_list,
            seed=args.seed,
            limit=args.limit,
            run_smoke=(not args.skip_http_smoke) and idx == 0,
            allow_download=args.fetch,
        )


if __name__ == "__main__":
    main()
