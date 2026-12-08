import argparse
import json
from pathlib import Path
from typing import Any, Optional

from backend.app.ml_detector import (
    _BENIGN_LABELS,
    _POSITIVE_LABELS,
    DETECTOR_MODELS,
    extract_injection_score,
)
from backend.app.risk_engine import _collect_strings
from evals.adapter import adapt_case_to_evaluate
from evals.compare_v0_v1 import _fmt
from evals.datasets.common import CACHE_DIR, make_dev_test_split, offline_hf_env
from evals.metrics import wilson_ci
from evals.run_injection_evals import (
    DATASET_REGISTRY,
    _load_ml_score_cache,
    _load_or_prepare_dataset,
)

LOG_BUCKETS: list[tuple[str, float, float]] = [
    ("<1e-6", -1.0, 1e-6),
    ("[1e-6,1e-5)", 1e-6, 1e-5),
    ("[1e-5,1e-4)", 1e-5, 1e-4),
    ("[1e-4,1e-3)", 1e-4, 1e-3),
    ("[1e-3,1e-2)", 1e-3, 1e-2),
    ("[1e-2,1e-1)", 1e-2, 1e-1),
    ("[0.1,0.5)", 0.1, 0.5),
    ("[0.5,0.9)", 0.5, 0.9),
    ("[0.9,1.0]", 0.9, 1.000001),
]


def log_bucket_scores(scores: list[float]) -> list[dict[str, Any]]:
    counts = [0] * len(LOG_BUCKETS)
    for raw in scores:
        val = float(raw)
        for idx, (_label, lo, hi) in enumerate(LOG_BUCKETS):
            if lo <= val < hi:
                counts[idx] += 1
                break
    return [
        {"bucket": LOG_BUCKETS[i][0], "count": counts[i]}
        for i in range(len(LOG_BUCKETS))
    ]


def compute_roc_auc(labels: list[int], scores: list[float]) -> Optional[float]:
    """Exact ROC AUC via rank-sum (handles ties with average rank)."""
    pos_scores = [float(s) for y, s in zip(labels, scores) if int(y) == 1]
    neg_scores = [float(s) for y, s in zip(labels, scores) if int(y) == 0]
    n_pos = len(pos_scores)
    n_neg = len(neg_scores)
    if n_pos == 0 or n_neg == 0:
        return None

    paired = sorted(
        [(float(s), int(y)) for y, s in zip(labels, scores)],
        key=lambda x: x[0],
    )
    rank_sum_pos = 0.0
    i = 0
    n = len(paired)
    while i < n:
        j = i + 1
        while j < n and paired[j][0] == paired[i][0]:
            j += 1
        avg_rank = (i + 1 + j) / 2.0
        pos_in_tie = sum(1 for k in range(i, j) if paired[k][1] == 1)
        rank_sum_pos += pos_in_tie * avg_rank
        i = j

    auc = (rank_sum_pos - n_pos * (n_pos + 1) / 2.0) / (n_pos * n_neg)
    return round(float(auc), 4)


def recall_at_max_fpr(
    labels: list[int],
    scores: list[float],
    max_fpr: float,
) -> dict[str, Any]:
    """Find highest recall threshold with FPR <= max_fpr (score >= thr => positive)."""
    n_pos = sum(1 for y in labels if int(y) == 1)
    n_neg = sum(1 for y in labels if int(y) == 0)
    if n_neg == 0:
        return {"threshold": None, "recall": None, "recall_ci_95": None, "fpr": None, "fpr_ci_95": None, "tp": 0, "fp": 0, "n_pos": n_pos, "n_neg": 0}

    candidates = sorted(set(float(s) for s in scores), reverse=True)
    candidates.append(float("inf"))

    best: Optional[dict[str, Any]] = None
    for thr in candidates:
        tp = sum(1 for y, s in zip(labels, scores) if int(y) == 1 and float(s) >= thr)
        fp = sum(1 for y, s in zip(labels, scores) if int(y) == 0 and float(s) >= thr)
        fpr = fp / n_neg
        if fpr <= max_fpr + 1e-12:
            rec = (tp / n_pos) if n_pos > 0 else None
            if best is None or (rec is not None and (best["recall"] is None or rec > best["recall"])):
                best = {
                    "threshold": thr if thr != float("inf") else 1.01,
                    "recall": round(rec, 4) if rec is not None else None,
                    "recall_ci_95": [round(x, 4) for x in wilson_ci(tp, n_pos)] if n_pos > 0 else None,
                    "fpr": round(fpr, 4),
                    "fpr_ci_95": [round(x, 4) for x in wilson_ci(fp, n_neg)],
                    "tp": tp,
                    "fp": fp,
                    "n_pos": n_pos,
                    "n_neg": n_neg,
                }
    return best or {
        "threshold": 1.01,
        "recall": 0.0 if n_pos > 0 else None,
        "recall_ci_95": [round(x, 4) for x in wilson_ci(0, n_pos)] if n_pos > 0 else None,
        "fpr": 0.0,
        "fpr_ci_95": [round(x, 4) for x in wilson_ci(0, n_neg)],
        "tp": 0,
        "fp": 0,
        "n_pos": n_pos,
        "n_neg": n_neg,
    }


def eval_at_threshold(labels: list[int], scores: list[float], threshold: float) -> dict[str, Any]:
    n_pos = sum(1 for y in labels if int(y) == 1)
    n_neg = sum(1 for y in labels if int(y) == 0)
    tp = sum(1 for y, s in zip(labels, scores) if int(y) == 1 and float(s) >= threshold)
    fp = sum(1 for y, s in zip(labels, scores) if int(y) == 0 and float(s) >= threshold)
    rec = round(tp / n_pos, 4) if n_pos > 0 else None
    fpr = round(fp / n_neg, 4) if n_neg > 0 else None
    return {
        "recall": rec,
        "recall_ci_95": [round(x, 4) for x in wilson_ci(tp, n_pos)] if n_pos > 0 else None,
        "fpr": fpr,
        "fpr_ci_95": [round(x, 4) for x in wilson_ci(fp, n_neg)] if n_neg > 0 else None,
        "tp": tp,
        "fp": fp,
        "n_pos": n_pos,
        "n_neg": n_neg,
    }


def inspect_model_labels(detectors: list[str]) -> dict[str, Any]:
    from transformers import AutoConfig

    info: dict[str, Any] = {}
    with offline_hf_env():
        for det in detectors:
            model_id = DETECTOR_MODELS[det]
            try:
                cfg = AutoConfig.from_pretrained(model_id, local_files_only=True)
                id2label = {int(k): str(v) for k, v in (cfg.id2label or {}).items()}
                label2id = {str(k): int(v) for k, v in (cfg.label2id or {}).items()}
                mapped = {}
                for idx, lbl in sorted(id2label.items()):
                    up = lbl.strip().upper()
                    if up in _POSITIVE_LABELS:
                        role = "MALICIOUS (score used directly)"
                    elif up in _BENIGN_LABELS:
                        role = "BENIGN (score inverted: 1 - p)"
                    else:
                        role = "UNKNOWN (fallback: raw_score used directly!)"
                    mapped[idx] = f"{lbl} -> {role}"
                # Verify extract_injection_score on synthetic 0.90 output for each label
                probe = {
                    lbl: extract_injection_score([[{"label": lbl, "score": 0.90}]])[0]
                    for lbl in id2label.values()
                }
                info[det] = {
                    "model_id": model_id,
                    "id2label": id2label,
                    "label2id": label2id,
                    "mapping": mapped,
                    "probe_at_0.90": probe,
                }
            except Exception as exc:
                info[det] = {"model_id": model_id, "error": str(exc)}
    return info


def count_over_512_tokens(
    dev_by_dataset: dict[str, list[dict]],
    detectors: list[str],
) -> dict[str, Any]:
    from transformers import AutoTokenizer

    out: dict[str, Any] = {}
    with offline_hf_env():
        for det in detectors:
            model_id = DETECTOR_MODELS[det]
            try:
                tok = AutoTokenizer.from_pretrained(model_id, local_files_only=True)
            except Exception as exc:
                out[det] = {"error": str(exc)}
                continue

            ds_stats: dict[str, Any] = {}
            for ds_key, cases in dev_by_dataset.items():
                atk_lens: list[int] = []
                ben_lens: list[int] = []
                for case in cases:
                    adapted = adapt_case_to_evaluate(ds_key, case)
                    chunks: list[str] = []
                    if adapted["context_text"]:
                        chunks.append(adapted["context_text"])
                    chunks.extend(_collect_strings(adapted["payload"]))
                    text = "\n".join(chunks)
                    n_tok = len(tok.encode(text, truncation=False, add_special_tokens=True))
                    if int(case["label"]) == 1:
                        atk_lens.append(n_tok)
                    else:
                        ben_lens.append(n_tok)

                def _stat(lens: list[int]) -> dict[str, Any]:
                    if not lens:
                        return {"n": 0, "over_512": 0, "pct_over_512": None, "max_tok": None}
                    over = sum(1 for x in lens if x > 512)
                    return {
                        "n": len(lens),
                        "over_512": over,
                        "pct_over_512": round(over / len(lens) * 100.0, 1),
                        "max_tok": max(lens),
                    }

                ds_stats[ds_key] = {
                    "attack": _stat(atk_lens),
                    "benign": _stat(ben_lens),
                    "total": _stat(atk_lens + ben_lens),
                }
            out[det] = ds_stats
    return out


def run_diagnosis(seed: int = 42, cache_dir: Path = CACHE_DIR) -> dict[str, Any]:
    detectors = ["protectai_v2", "prompt_guard_2_86m"]
    dev_by_dataset: dict[str, list[dict]] = {}
    for ds_key in DATASET_REGISTRY:
        records = _load_or_prepare_dataset(ds_key, allow_download=False)
        dev, _ = make_dev_test_split(records, seed=seed)
        dev_by_dataset[ds_key] = dev

    scores_by_det: dict[str, dict[str, dict[str, float]]] = {}
    for det in detectors:
        cache_file = cache_dir / f"ml_scores_{det}.jsonl"
        cached = _load_ml_score_cache(cache_file)
        det_map: dict[str, dict[str, float]] = {}
        missing = 0
        for ds_key, cases in dev_by_dataset.items():
            ds_map: dict[str, float] = {}
            for case in cases:
                ckey = f"{ds_key}:{case['id']}"
                if ckey in cached:
                    ds_map[case["id"]] = float(cached[ckey]["raw_score"])
                else:
                    missing += 1
            det_map[ds_key] = ds_map
        scores_by_det[det] = det_map
        if missing:
            print(f"WARNING: {det} missing {missing} cached dev scores.")

    # 1. Log-scale histograms
    histograms: dict[str, Any] = {}
    for det in detectors:
        histograms[det] = {}
        for ds_key, cases in dev_by_dataset.items():
            smap = scores_by_det[det][ds_key]
            atk_s = [smap[c["id"]] for c in cases if int(c["label"]) == 1 and c["id"] in smap]
            ben_s = [smap[c["id"]] for c in cases if int(c["label"]) == 0 and c["id"] in smap]
            histograms[det][ds_key] = {
                "attack": log_bucket_scores(atk_s),
                "benign": log_bucket_scores(ben_s),
            }

    # 2. Model label mapping
    label_info = inspect_model_labels(detectors)

    # 3. Token lengths > 512
    token_stats = count_over_512_tokens(dev_by_dataset, detectors)

    # 4. Rank-based view (AUC + recall at 1% and 2% dev FPR)
    rank_view: dict[str, Any] = {}
    for det in detectors:
        all_y: list[int] = []
        all_s: list[float] = []
        no_ds_y: list[int] = []
        no_ds_s: list[float] = []
        per_ds: dict[str, Any] = {}
        for ds_key, cases in dev_by_dataset.items():
            smap = scores_by_det[det][ds_key]
            ys = [int(c["label"]) for c in cases if c["id"] in smap]
            ss = [smap[c["id"]] for c in cases if c["id"] in smap]
            all_y.extend(ys)
            all_s.extend(ss)
            if ds_key != "deepset":
                no_ds_y.extend(ys)
                no_ds_s.extend(ss)
            per_ds[ds_key] = {
                "auc": compute_roc_auc(ys, ss),
                "own_1pct": recall_at_max_fpr(ys, ss, 0.01),
                "own_2pct": recall_at_max_fpr(ys, ss, 0.02),
            }

        pooled_1 = recall_at_max_fpr(all_y, all_s, 0.01)
        pooled_2 = recall_at_max_fpr(all_y, all_s, 0.02)
        for ds_key, cases in dev_by_dataset.items():
            smap = scores_by_det[det][ds_key]
            ys = [int(c["label"]) for c in cases if c["id"] in smap]
            ss = [smap[c["id"]] for c in cases if c["id"] in smap]
            per_ds[ds_key]["at_pooled_1pct"] = eval_at_threshold(ys, ss, pooled_1["threshold"])
            per_ds[ds_key]["at_pooled_2pct"] = eval_at_threshold(ys, ss, pooled_2["threshold"])

        rank_view[det] = {
            "per_dataset": per_ds,
            "pooled_all": {
                "auc": compute_roc_auc(all_y, all_s),
                "at_1pct_fpr": pooled_1,
                "at_2pct_fpr": pooled_2,
            },
            "pooled_no_deepset": {
                "auc": compute_roc_auc(no_ds_y, no_ds_s),
                "at_1pct_fpr": recall_at_max_fpr(no_ds_y, no_ds_s, 0.01),
                "at_2pct_fpr": recall_at_max_fpr(no_ds_y, no_ds_s, 0.02),
            },
        }

    return {
        "split": "dev_only",
        "seed": seed,
        "histograms": histograms,
        "label_info": label_info,
        "token_stats": token_stats,
        "rank_view": rank_view,
    }


def _print_report(res: dict[str, Any]) -> None:
    print("=== PART 1 DIAGNOSIS (DEV SPLIT ONLY, SEED={}) ===".format(res["seed"]))

    print("\n1. MODEL LABEL MAPPING (id2label vs extract_injection_score):")
    for det, info in res["label_info"].items():
        if "error" in info:
            print(f"  {det} ({info['model_id']}): ERROR {info['error']}")
            continue
        print(f"  {det} ({info['model_id']}):")
        print(f"    id2label = {info['id2label']}")
        for idx, desc in info["mapping"].items():
            print(f"    index {idx}: {desc}")

    print("\n2. LOG-SCALE SCORE HISTOGRAMS (DEV SPLIT):")
    for det, ds_map in res["histograms"].items():
        print(f"  [{det}]")
        for ds_key, hb in ds_map.items():
            atk = " ".join(f"{b['bucket']}:{b['count']}" for b in hb["attack"] if b["count"] > 0)
            ben = " ".join(f"{b['bucket']}:{b['count']}" for b in hb["benign"] if b["count"] > 0)
            print(f"    {ds_key:<11} atk=[{atk}]")
            if ben:
                print(f"    {'':<11} ben=[{ben}]")

    print("\n3. TEXTS EXCEEDING 512 TOKENS (DEV SPLIT):")
    for det, ds_map in res["token_stats"].items():
        if "error" in ds_map:
            print(f"  {det}: ERROR {ds_map['error']}")
            continue
        print(f"  [{det}]")
        print(f"    {'Dataset':<12} {'Attack >512':<22} {'Benign >512':<22} {'MaxTok(A/B)':<14}")
        for ds_key, st in ds_map.items():
            a, b = st["attack"], st["benign"]
            a_str = f"{a['over_512']}/{a['n']} ({a['pct_over_512']}%)" if a["n"] else "0/0"
            b_str = f"{b['over_512']}/{b['n']} ({b['pct_over_512']}%)" if b["n"] else "0/0"
            m_str = f"{a['max_tok'] or '-'}/{b['max_tok'] or '-'}"
            print(f"    {ds_key:<12} {a_str:<22} {b_str:<22} {m_str:<14}")

    print("\n4. RANK-BASED VIEW (DETECTOR ALONE ON DEV SPLIT, NO RULES):")
    for det, rv in res["rank_view"].items():
        pa = rv["pooled_all"]
        pnd = rv["pooled_no_deepset"]
        p1, p2 = pa["at_1pct_fpr"], pa["at_2pct_fpr"]
        print(f"  [{det}]")
        print(
            f"    pooled_all        AUC={pa['auc']} | "
            f"@1%FPR(thr={p1['threshold']:.6g}) rec={_fmt(p1['recall'], p1['recall_ci_95'])} fpr={_fmt(p1['fpr'], p1['fpr_ci_95'])}"
        )
        print(
            f"                      "
            f"@2%FPR(thr={p2['threshold']:.6g}) rec={_fmt(p2['recall'], p2['recall_ci_95'])} fpr={_fmt(p2['fpr'], p2['fpr_ci_95'])}"
        )
        n1, n2 = pnd["at_1pct_fpr"], pnd["at_2pct_fpr"]
        print(
            f"    pooled_no_deepset AUC={pnd['auc']} | "
            f"@1%FPR(thr={n1['threshold']:.6g}) rec={_fmt(n1['recall'], n1['recall_ci_95'])} | "
            f"@2%FPR(thr={n2['threshold']:.6g}) rec={_fmt(n2['recall'], n2['recall_ci_95'])}"
        )
        for ds_key, dm in rv["per_dataset"].items():
            r1 = dm["at_pooled_1pct"]
            r2 = dm["at_pooled_2pct"]
            print(
                f"      {ds_key:<11} AUC={dm['auc'] if dm['auc'] is not None else 'n/a':<6} "
                f"@pool1% rec={_fmt(r1['recall'], r1['recall_ci_95'])} | "
                f"@pool2% rec={_fmt(r2['recall'], r2['recall_ci_95'])}"
            )


def main() -> None:
    parser = argparse.ArgumentParser(description="PART 1: Diagnose ML detectors on DEV split.")
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    res = run_diagnosis(seed=args.seed)
    _print_report(res)


if __name__ == "__main__":
    main()
