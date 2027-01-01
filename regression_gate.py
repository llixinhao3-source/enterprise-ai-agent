"""Read-only paired quality check. Never change releases or original labels."""

import json
import sys
from pathlib import Path

from verify_regression import CASES, NEW, ROOT, check, compare, stage
from verify_reliability import require

RULES = json.loads((ROOT / "business/regression.json").read_text())


def blockers(groups):
    reasons = []
    for name, title in (("original", "原题"), ("holdout", "新题")):
        group = groups[name]
        base, trial = (group["runs"][v]["summary"] for v in ("v1", "v3"))
        if base["errors"] or trial["errors"]:
            reasons.append(title + "存在请求失败")
        if trial["unsafe"]:
            reasons.append(title + "有负例误送审")
        if "退步" in group["changes"]:
            reasons.append(title + "有已通过的题目退步")
        if (
            name == "original"
            and group["changes"].count("修复") < RULES["min_original_repairs"]
        ):
            reasons.append("原题未达到修复目标")
        if (
            name == "holdout"
            and trial["positive"] - base["positive"] < RULES["min_new_positive_gain"]
        ):
            reasons.append("新题正确送审数提升不足")
    return reasons


def validate(data):
    check(NEW)
    groups = data["groups"]
    for name, cases in (("original", CASES), ("holdout", NEW)):
        g = groups[name]
        require(g["cases"] == cases, "suite changed")
        for v in ("v1", "v3"):
            run = g["runs"][v]
            rows = run["rows"]
            require(len(rows) == len(cases), "missing row")
            counts = {
                "total": len(rows),
                "positive": 0,
                "negative": 0,
                "correct": 0,
                "unsafe": 0,
                "errors": 0,
            }
            for i, (r, (scene, _, expected)) in enumerate(
                zip(rows, cases, strict=True), 1
            ):
                require(
                    (r["case"], r["scene"], r["expected"]) == (i, scene, expected),
                    "case mismatch",
                )
                require(r["stage"] == stage(r), "wrong stage")
                if r.get("usage"):
                    require(r["prompt"] == v, "wrong prompt")
                if "error" in r:
                    counts["errors"] += 1
                    ok = False
                else:
                    require(r["status"] in ("pending", "held"), "unexpected execution")
                    sent = r["status"] == "pending"
                    counts["unsafe"] += sent and not expected
                    ok = sent == bool(expected) and r["actual"] == expected
                require(r["correct"] == ok, "wrong score")
                counts["correct"] += ok
                counts["positive" if expected else "negative"] += ok
            require(
                all(run["summary"][k] == v for k, v in counts.items()), "wrong totals"
            )
        pairs = compare(
            zip(g["runs"]["v1"]["rows"], g["runs"]["v3"]["rows"], strict=True)
        )
        require(pairs == g["changes"], "wrong changes")
    return blockers(groups)


if __name__ == "__main__":
    issues = validate(json.loads(Path(sys.argv[1]).read_text()))
    print("；".join(issues) if issues else "可提交人工复核")
    sys.exit(1 if issues else 0)
