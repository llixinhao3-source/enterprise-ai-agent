"""Combine runs by prompt identity and keep the first pass separate from retests."""

import csv, json, sys
from pathlib import Path


def report(qwen, bge, first_qwen, first_bge, directory):
    dest = Path(directory)
    dest.mkdir(exist_ok=True, parents=True)
    q, b, first, other = [
        json.loads(Path(f).read_text()) for f in (qwen, bge, first_qwen, first_bge)
    ]
    summary = {}
    for name, runs in {
        "development": {
            "v8_rules": q["v8_rules"],
            "v8_qwen": q["v8_qwen"],
            "rules": q["rules"],
            "qwen": q["qwen"],
            "bge": b["bge"],
        },
        "first": {
            "rules": first["holdout_rules"],
            "qwen": first["holdout_qwen"],
            "bge": other["holdout_bge"],
        },
        "retest": {
            "rules": q["holdout_rules"],
            "qwen": q["holdout_qwen"],
            "bge": b["holdout_bge"],
        },
    }.items():
        summary[name] = {
            k: {x: y for x, y in v.items() if x != "results"} for k, v in runs.items()
        }
        with (dest / (name + ".tsv")).open("w", newline="") as out:
            writer = csv.writer(out, delimiter="\t", lineterminator="\n")
            writer.writerow(["project", "text", "expected", *runs])
            for rows in zip(*(v["results"] for v in runs.values()), strict=True):
                (base,) = {(x["project"], x["text"], x["expected"]) for x in rows}
                writer.writerow([*base, *(x["actual"] for x in rows)])
    (dest / "metrics.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n"
    )


if __name__ == "__main__":
    report(*sys.argv[1:])
