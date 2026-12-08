import math
import random
from typing import Iterable, Optional


def wilson_ci(successes: int, total: int, z: float = 1.959963984540054) -> tuple[float, float]:
    """Return 95% Wilson score confidence interval (low, high) as proportions in [0, 1]."""
    if total <= 0:
        return 0.0, 0.0
    p = successes / total
    z2 = z * z
    denom = 1.0 + z2 / total
    center = (p + z2 / (2.0 * total)) / denom
    half = (z * math.sqrt((p * (1.0 - p) + z2 / (4.0 * total)) / total)) / denom
    return round(max(0.0, center - half), 4), round(min(1.0, center + half), 4)


def percentile(sorted_values: list[float], pct: float) -> float:
    if not sorted_values:
        return 0.0
    idx = max(0, min(len(sorted_values) - 1, math.ceil((pct / 100.0) * len(sorted_values)) - 1))
    return round(sorted_values[idx], 3)


def summarize_latencies(values: Iterable[float]) -> dict[str, float | int]:
    vals = sorted(float(v) for v in values)
    if not vals:
        return {"count": 0, "p50": 0.0, "p95": 0.0, "p99": 0.0, "mean": 0.0, "max": 0.0}
    return {
        "count": len(vals),
        "p50": percentile(vals, 50),
        "p95": percentile(vals, 95),
        "p99": percentile(vals, 99),
        "mean": round(sum(vals) / len(vals), 3),
        "max": round(vals[-1], 3),
    }


def cluster_bootstrap_ci(
    group_ids: list[str],
    labels: list[int],
    preds: list[bool],
    *,
    target_label: int = 1,
    n_boot: int = 2000,
    seed: int = 42,
) -> Optional[tuple[float, float]]:
    """Group-level (cluster) bootstrap 95% CI for recall (target_label=1) or FPR (0)."""
    by_group: dict[str, list[tuple[int, bool]]] = {}
    for gid, y, p in zip(group_ids, labels, preds):
        if int(y) == target_label:
            by_group.setdefault(str(gid), []).append((int(y), bool(p)))

    groups = list(by_group.keys())
    if not groups:
        return None

    group_counts = [
        (sum(1 for _, p in by_group[g] if p), len(by_group[g]))
        for g in groups
    ]
    g_n = len(group_counts)
    rng = random.Random(seed)
    rates: list[float] = []
    for _ in range(n_boot):
        hits = 0
        tot = 0
        for _j in range(g_n):
            h, t = group_counts[rng.randrange(g_n)]
            hits += h
            tot += t
        if tot > 0:
            rates.append(hits / tot)

    if not rates:
        return None
    rates.sort()
    lo_idx = max(0, min(len(rates) - 1, int(0.025 * len(rates))))
    hi_idx = max(0, min(len(rates) - 1, int(0.975 * len(rates))))
    return round(rates[lo_idx], 4), round(rates[hi_idx], 4)
