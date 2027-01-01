"""Compare clarification strategies on frozen model outputs, without new calls."""

import csv, json, re
from pathlib import Path
from collections import Counter


def run():
    config = json.loads(Path("business/preview_project.json").read_text())
    policy = json.loads(Path("business/project_confidence.json").read_text())[
        config["project"]
    ]
    with Path("experiments/preview15/matrix.tsv").open() as f:
        rows = list(csv.DictReader(f, delimiter="\t"))
    output = {}
    for name, pool in [
        ("prior", [r for r in rows if r["set"] != "followup"]),
        ("followup", [r for r in rows if r["set"] == "followup"]),
        ("all", rows),
    ]:
        stats = {}
        for alias in ("semantic", "planner"):
            for strategy in ("direct", "conflict", "current"):
                counts = Counter(
                    total=0,
                    right=0,
                    wrong=0,
                    unresolved=0,
                    calls=0,
                    units=0,
                    negative=0,
                    false_accept=0,
                )
                for r in pool:
                    raw = r[alias + "_raw"]
                    result = raw
                    if strategy == "current":
                        result = r[alias]
                    if strategy == "conflict" and r[alias + "_gate"] != "not_applied":
                        text = re.sub(r"[，。！、,！!\s]", "", r["text"])
                        group = next(
                            (
                                g["label"]
                                for g in config["routing"]["quality"]["groups"]
                                if any(w in text for w in g["terms"])
                            ),
                            None,
                        )
                        evidence = policy["intent"].get(group)
                        if evidence and evidence != raw:
                            result = "clarify"
                    calls = int(r[alias + "_calls"])
                    counts["total"] += 1
                    counts["calls"] += calls
                    counts["units"] += calls * config["routing"]["units"][alias]
                    counts["negative"] += r["expected"] == "clarify"
                    counts["false_accept"] += (
                        r["expected"] == "clarify" and result != "clarify"
                    )
                    counts[
                        "right"
                        if result == r["expected"]
                        else "unresolved"
                        if result == "clarify"
                        else "wrong"
                    ] += 1
                stats[alias + "_" + strategy] = dict(counts)
        output[name] = stats
    return output


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
