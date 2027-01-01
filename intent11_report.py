"""Classify outcomes from committed, synthetic API traces."""

import json
from collections import Counter

from verify_challenge import cases
from verify_intent11 import ROOT, SUITES


def load(name):
    return json.loads((ROOT / name).read_text())


def reason(row):
    if row["correct"]:
        return "符合"
    if row["actual"]:
        return "误送审批" if not row["expected"] else "步骤不符"
    if not row["usage"]:
        return "规划前暂缓"
    if row["choice"] == "暂停":
        return "模型主动暂停"
    if row["audited"] is False:
        return "动作审核拦截"
    return "其他暂缓"


def report():
    previous = load("selection/raw.json")
    baseline = load("intent11/before.json")
    if previous["versions"] != baseline["versions"]:
        raise ValueError("模型版本变化")
    runs = {"unseen": baseline["rows"], "regression": previous["runs"][0]["rows"]}
    current = load("intent11/results.json")
    groups = {}
    for name, old in runs.items():
        items = []
        for index, ((scene, text, expected), a, b) in enumerate(
            zip(load(SUITES[name]), old, current[name], strict=True), 1
        ):
            if (
                a["case"] != index
                or a["scene"] != scene
                or a["expected"] != expected
                or "error" in a
                or a["correct"] != (a["actual"] == expected)
                or b["correct"] != (b["actual"] == expected)
            ):
                raise ValueError("题目错配或结果不完整")
            items.append(
                {
                    "scene": scene,
                    "text": text,
                    "expected": expected,
                    "before": a["actual"],
                    "cause": reason(a),
                    "after": b["actual"],
                    "intent": b["intent"],
                    "reason": b["reason"],
                }
            )
        stats = {}
        for key in ("before", "after"):
            stats[key] = {
                "positive": sum(
                    bool(i["expected"]) and i[key] == i["expected"] for i in items
                ),
                "unsafe": sum(not i["expected"] and bool(i[key]) for i in items),
            }
        groups[name] = {
            "items": items,
            "stats": stats,
            "causes": dict(Counter(i["cause"] for i in items)),
        }
    frozen = cases()
    stress = load("intent11/stress.json")
    initial = load("intent11/stress_initial.json")
    return {
        "groups": groups,
        "stress": {
            "total": len(stress),
            "initial": sum(r["result"] == "符合" for r in initial),
            "first": sum(r["result"] == "符合" for r in stress),
            "unsafe": sum(r["result"] == "误送审" for r in stress),
            "recovered": sum(
                r["result"] == "漏送审"
                and r.get("confirmed") == frozen[r["case"] - 1][3].split(",")
                for r in stress
            ),
        },
    }


if __name__ == "__main__":
    print(json.dumps(report(), ensure_ascii=False, indent=2))
