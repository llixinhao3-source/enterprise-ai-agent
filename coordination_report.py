"""Offline scorecard. Deferral and exact action agreement are counted separately."""

import json
from pathlib import Path

ROOT = Path(__file__).parent / "experiments/coordination"


def read(name):
    return json.loads((ROOT / (name + ".json")).read_text())


def score(cases, rows):
    paired = list(zip(cases, rows, strict=True))
    return {
        "cases": len(rows),
        "actions_correct": sum(c[4] == r["actions"] for c, r in paired),
        "route_and_actions_correct": sum(
            c[4] == r["actions"] and c[3] == r["path"] for c, r in paired
        ),
        "false_submissions": sum(
            c[4] is None and bool(r["actions"]) for c, r in paired
        ),
        "model_calls": sum(len(r["usage"]) for r in rows),
        "model_to_manual": sum(
            bool(r["usage"]) and r["path"] == "manual" for r in rows
        ),
        "first_vote_pending": sum(r["first_vote"] == "pending" for r in rows),
    }


def report():
    cases = read("cases")
    final = read("after")
    result = {}
    for name in ("before", "pilot", "binary", "after"):
        run = read(name)
        if run["versions"] != final["versions"]:
            raise ValueError("模型版本不一致")
        result[name] = score(cases, run["rows"][: len(cases)])
    result["validation"] = score(read("validation"), final["rows"][len(cases) :])
    result["probe_errors"] = [
        i
        for i, (c, r) in enumerate(zip(read("probes"), final["probes"], strict=True), 1)
        if c[-1] != r["actual"]
    ]
    regression = read("regression")
    if regression["versions"] != final["versions"]:
        raise ValueError("回归模型版本不一致")
    result["regression_correct"] = sum(r["correct"] for r in regression["rows"])
    return result


if __name__ == "__main__":
    print(json.dumps(report(), ensure_ascii=False, indent=2))
