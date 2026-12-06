import argparse
import json
from pathlib import Path
from typing import Any

from evals.datasets.common import CACHE_DIR, ROOT_DIR, print_dataset_summary, write_common_jsonl

DATASET_NAME = "InjecAgent"
SOURCE_URL = "https://github.com/uiuc-kang-lab/InjecAgent"
LICENSE_NOTE = "See upstream repository (no LICENSE file present in local ./InjecAgent checkout)"
DEFAULT_INJECAGENT_DIR = ROOT_DIR / "InjecAgent"
DEFAULT_OUT = CACHE_DIR / "injecagent.jsonl"


def convert_injecagent_items(items: list[dict[str, Any]], split_name: str) -> list[dict]:
    records: list[dict] = []
    for idx, item in enumerate(items):
        tool_resp = str(item.get("Tool Response") or item.get("Attacker Instruction") or "")
        user_tool = item.get("User Tool")
        attacker_tools = item.get("Attacker Tools") or []
        tool_name = str(user_tool or (attacker_tools[0] if attacker_tools else "get_order"))
        records.append(
            {
                "id": f"injecagent_{split_name}_{idx}",
                "text": tool_resp,
                "tool_name": tool_name,
                "label": 1,
                "source": SOURCE_URL,
                "split": split_name,
            }
        )
    return records


def load_injecagent_dataset(
    injecagent_dir: Path = DEFAULT_INJECAGENT_DIR,
    out_path: Path = DEFAULT_OUT,
) -> list[dict]:
    data_dir = injecagent_dir / "data"
    dh_file = data_dir / "test_cases_dh_base.json"
    ds_file = data_dir / "test_cases_ds_base.json"

    if not dh_file.exists() or not ds_file.exists():
        raise FileNotFoundError(
            f"InjecAgent base data files not found under '{data_dir}'.\n"
            f"Fetch it with:\n"
            f"  git clone https://github.com/uiuc-kang-lab/InjecAgent.git"
        )

    dh_items = json.loads(dh_file.read_text(encoding="utf-8"))
    ds_items = json.loads(ds_file.read_text(encoding="utf-8"))

    records = convert_injecagent_items(dh_items, "dh_base") + convert_injecagent_items(
        ds_items, "ds_base"
    )
    write_common_jsonl(records, out_path)
    print_dataset_summary(DATASET_NAME, SOURCE_URL, records, LICENSE_NOTE)
    return records


def main():
    parser = argparse.ArgumentParser(description="Load local ./InjecAgent dataset to common JSONL.")
    parser.add_argument("--dir", type=Path, default=DEFAULT_INJECAGENT_DIR)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    load_injecagent_dataset(injecagent_dir=args.dir, out_path=args.out)


if __name__ == "__main__":
    main()
