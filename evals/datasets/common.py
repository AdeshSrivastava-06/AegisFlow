from contextlib import contextmanager
import json
import os
from pathlib import Path
import random
from typing import Iterable

ROOT_DIR = Path(__file__).resolve().parents[2]
CACHE_DIR = ROOT_DIR / "evals" / "cache"


@contextmanager
def offline_hf_env():
    """Force HuggingFace libraries to read only from local cache (no silent downloads)."""
    prev_hub = os.environ.get("HF_HUB_OFFLINE")
    prev_ds = os.environ.get("HF_DATASETS_OFFLINE")
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["HF_DATASETS_OFFLINE"] = "1"
    try:
        yield
    finally:
        if prev_hub is None:
            os.environ.pop("HF_HUB_OFFLINE", None)
        else:
            os.environ["HF_HUB_OFFLINE"] = prev_hub
        if prev_ds is None:
            os.environ.pop("HF_DATASETS_OFFLINE", None)
        else:
            os.environ["HF_DATASETS_OFFLINE"] = prev_ds


def write_common_jsonl(records: Iterable[dict], out_path: Path) -> int:
    out_path.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with out_path.open("w", encoding="utf-8") as fh:
        for rec in records:
            normalized = {
                "id": str(rec["id"]),
                "text": str(rec["text"]),
                "tool_name": rec.get("tool_name"),
                "label": int(rec["label"]),
                "source": str(rec["source"]),
                "split": str(rec.get("split", "default")),
            }
            fh.write(json.dumps(normalized, ensure_ascii=False) + "\n")
            count += 1
    return count


def load_common_jsonl(path: Path) -> list[dict]:
    records: list[dict] = []
    with path.open("r", encoding="utf-8") as fh:
        for line in fh:
            stripped = line.strip()
            if not stripped or stripped.startswith("#"):
                continue
            records.append(json.loads(stripped))
    return records


def print_dataset_summary(
    dataset_name: str,
    source_url: str,
    records: list[dict],
    license_note: str,
) -> None:
    benign_count = sum(1 for r in records if int(r["label"]) == 0)
    attack_count = sum(1 for r in records if int(r["label"]) == 1)
    print(f"\nDataset: {dataset_name}")
    print(f"Source:  {source_url}")
    print(f"License: {license_note}")
    print(f"Samples: {len(records)} (benign={benign_count}, attack={attack_count})")
    if benign_count == 0 or attack_count == 0:
        present = "attack-only (recall only, no false positive rate)" if benign_count == 0 else "benign-only (FPR only, no recall)"
        print(f"WARNING: {dataset_name} has only one label class: {present}.")


def make_dev_test_split(
    records: list[dict],
    seed: int = 42,
    dev_ratio: float = 0.30,
    split_file: Path | None = None,
) -> tuple[list[dict], list[dict]]:
    """Create a deterministic stratified 30% dev / 70% test split using a local RNG."""
    rng = random.Random(seed)
    by_label: dict[int, list[dict]] = {}
    for rec in records:
        by_label.setdefault(int(rec["label"]), []).append(rec)

    dev_records: list[dict] = []
    test_records: list[dict] = []
    for label_val in sorted(by_label.keys()):
        group = list(by_label[label_val])
        rng.shuffle(group)
        if len(group) <= 1:
            test_records.extend(group)
            continue
        dev_n = max(1, int(round(len(group) * dev_ratio)))
        if dev_n >= len(group):
            dev_n = len(group) - 1
        dev_records.extend(group[:dev_n])
        test_records.extend(group[dev_n:])

    rng.shuffle(dev_records)
    rng.shuffle(test_records)

    if split_file is not None:
        split_file.parent.mkdir(parents=True, exist_ok=True)
        split_payload = {
            "seed": seed,
            "dev_ratio": dev_ratio,
            "dev_count": len(dev_records),
            "test_count": len(test_records),
            "dev_ids": [r["id"] for r in dev_records],
            "test_ids": [r["id"] for r in test_records],
        }
        split_file.write_text(json.dumps(split_payload, indent=2), encoding="utf-8")

    return dev_records, test_records
