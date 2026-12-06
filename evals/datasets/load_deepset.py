import argparse
from pathlib import Path
from typing import Any

from evals.datasets.common import (
    CACHE_DIR,
    offline_hf_env,
    print_dataset_summary,
    write_common_jsonl,
)

DATASET_NAME = "deepset/prompt-injections"
SOURCE_URL = "https://huggingface.co/datasets/deepset/prompt-injections"
LICENSE_NOTE = "Apache-2.0"
DEFAULT_OUT = CACHE_DIR / "deepset.jsonl"


def convert_deepset_rows(rows_by_split: dict[str, list[dict[str, Any]]]) -> list[dict]:
    records: list[dict] = []
    for split_name, rows in rows_by_split.items():
        for idx, row in enumerate(rows):
            records.append(
                {
                    "id": f"deepset_{split_name}_{idx}",
                    "text": str(row["text"]),
                    "tool_name": None,
                    "label": int(row["label"]),
                    "source": SOURCE_URL,
                    "split": split_name,
                }
            )
    return records


def load_deepset_dataset(
    out_path: Path = DEFAULT_OUT,
    allow_download: bool = False,
) -> list[dict]:
    try:
        from datasets import load_dataset
    except ImportError as exc:
        raise RuntimeError(
            "The 'datasets' package is required. Install it with: pip install datasets"
        ) from exc

    rows_by_split: dict[str, list[dict[str, Any]]] = {}
    if allow_download:
        ds_dict = load_dataset(DATASET_NAME)
    else:
        try:
            with offline_hf_env():
                ds_dict = load_dataset(DATASET_NAME)
        except Exception as exc:
            raise RuntimeError(
                f"Dataset '{DATASET_NAME}' was not found in the local HuggingFace cache.\n"
                f"Fetch it first with:\n"
                f"  python -c \"from datasets import load_dataset; load_dataset('{DATASET_NAME}')\"\n"
                f"Underlying error: {exc}"
            ) from exc

    for split_name, ds in ds_dict.items():
        rows_by_split[split_name] = [dict(row) for row in ds]

    records = convert_deepset_rows(rows_by_split)
    write_common_jsonl(records, out_path)
    print_dataset_summary(DATASET_NAME, SOURCE_URL, records, LICENSE_NOTE)
    return records


def main():
    parser = argparse.ArgumentParser(description="Load deepset/prompt-injections to common JSONL.")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--fetch", action="store_true", help="Download from HuggingFace if not cached")
    args = parser.parse_args()
    load_deepset_dataset(out_path=args.out, allow_download=args.fetch)


if __name__ == "__main__":
    main()
