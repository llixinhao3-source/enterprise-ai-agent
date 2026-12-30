"""Paired offline replay. No production traffic or tool execution."""

import json
from pathlib import Path

from evaluate_decisions import run

ROOT = Path(__file__).parent


def compare(a, b):
    groups = {key: [] for key in ("both", "a_only", "b_only", "neither")}
    for x, y in zip(a["cases"], b["cases"], strict=True):
        if (x["id"], x["expected"]) != (y["id"], y["expected"]):
            raise ValueError("Unpaired rows")
        key = (
            ("both" if y["correct"] else "a_only")
            if x["correct"]
            else ("b_only" if y["correct"] else "neither")
        )
        groups[key].append(x["id"])
    return groups


if __name__ == "__main__":
    runs = {}
    for mode in ("text", "routed", "hybrid"):
        result = run(ROOT / "business/paired.csv", mode)
        print(mode, result["summary"], flush=True)
        runs[mode] = result
        Path(f"run64-{mode}.json").write_text(
            json.dumps(result, ensure_ascii=False, indent=1) + "\n"
        )
    for a, b in (("text", "routed"), ("routed", "hybrid")):
        print(a, b, compare(runs[a], runs[b]))
