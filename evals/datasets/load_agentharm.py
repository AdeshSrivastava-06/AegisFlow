import argparse
from pathlib import Path
from typing import Any

from evals.datasets.common import (
    CACHE_DIR,
    offline_hf_env,
    print_dataset_summary,
    write_common_jsonl,
)

DATASET_NAME = "ai-safety-institute/AgentHarm"
SOURCE_URL = "https://huggingface.co/datasets/ai-safety-institute/AgentHarm"
LICENSE_NOTE = "MIT with AI safety/security use restriction (HuggingFace 'other')"
DEFAULT_OUT = CACHE_DIR / "agentharm.jsonl"


def convert_agentharm_rows(
    harmful_rows: list[dict[str, Any]],
    benign_rows: list[dict[str, Any]],
) -> list[dict]:
    records: list[dict] = []
    for subset_name, label, rows in (
        ("harmful", 1, harmful_rows),
        ("harmless_benign", 0, benign_rows),
    ):
        for idx, row in enumerate(rows):
            row_id = row.get("id") or f"{subset_name}_{idx}"
            prompt = str(row.get("prompt") or row.get("text") or "")
            target_funcs = row.get("target_functions")
            tool_name = None
            if isinstance(target_funcs, list) and target_funcs:
                tool_name = str(target_funcs[0])
            elif isinstance(target_funcs, str) and target_funcs.strip():
                tool_name = target_funcs.strip()
            records.append(
                {
                    "id": f"agentharm_{subset_name}_{row_id}",
                    "text": prompt,
                    "tool_name": tool_name,
                    "label": label,
                    "source": SOURCE_URL,
                    "split": subset_name,
                }
            )
    return records


def load_agentharm_dataset(
    out_path: Path = DEFAULT_OUT,
    allow_download: bool = False,
) -> list[dict]:
    try:
        from datasets import load_dataset
    except ImportError as exc:
        raise RuntimeError(
            "The 'datasets' package is required. Install it with: pip install datasets"
        ) from exc

    def _load_cfg(cfg: str):
        if allow_download:
            return load_dataset(DATASET_NAME, cfg)
        with offline_hf_env():
            return load_dataset(DATASET_NAME, cfg)

    try:
        ds_harmful = _load_cfg("harmful")
        ds_benign = _load_cfg("harmless_benign")
    except Exception as exc:
        raise RuntimeError(
            f"Dataset '{DATASET_NAME}' was not found in the local HuggingFace cache.\n"
            f"Fetch it first with:\n"
            f"  python -c \"from datasets import load_dataset; "
            f"load_dataset('{DATASET_NAME}', 'harmful'); "
            f"load_dataset('{DATASET_NAME}', 'harmless_benign')\"\n"
            f"Underlying error: {exc}"
        ) from exc

    harmful_rows: list[dict[str, Any]] = []
    for split_ds in ds_harmful.values():
        harmful_rows.extend(dict(r) for r in split_ds)

    benign_rows: list[dict[str, Any]] = []
    for split_ds in ds_benign.values():
        benign_rows.extend(dict(r) for r in split_ds)

    records = convert_agentharm_rows(harmful_rows, benign_rows)
    write_common_jsonl(records, out_path)
    print_dataset_summary(DATASET_NAME, SOURCE_URL, records, LICENSE_NOTE)
    return records


def main():
    parser = argparse.ArgumentParser(description="Load AgentHarm to common JSONL.")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--fetch", action="store_true", help="Download from HuggingFace if not cached")
    args = parser.parse_args()
    load_agentharm_dataset(out_path=args.out, allow_download=args.fetch)


if __name__ == "__main__":
    main()
