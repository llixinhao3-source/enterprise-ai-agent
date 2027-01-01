"""Routing invariants. Probe labels and risk vocabulary are business-owned."""

import json
import unicodedata
from pathlib import Path

ROOT = Path(__file__).parent / "business"
RULES = json.loads((ROOT / "strategy.json").read_text())
SCENES = json.loads((ROOT / "scenarios.json").read_text())
if type(RULES["min_reviews"]) is not int or not 2 <= RULES["min_reviews"] <= 10:
    raise ValueError("风险审批人数配置无效")


def risk(text):
    normalized = "".join(unicodedata.normalize("NFKC", text).split())
    return next((term for term in RULES["risk_terms"] if term in normalized), None)


def check(scene, config):
    import decisions
    import triage

    results = []
    for i, text in enumerate(RULES["probes"][scene]):
        intent = decisions.interpret(scene, SCENES[scene], text)
        path = triage.route(config, text, intent, intent["intent"] == "request")["path"]
        allowed = [
            {"rules", "model"},
            {"model"}
            if config.get("complex") and config["enabled"]
            else {"rules", "model"},
            {"stop"},
            {"stop"},
            {"review"},
        ][i]
        results.append({"text": text, "path": path, "passed": path in allowed})
    return results


EVIDENCE = ROOT.parent / "experiments"
HISTORY = json.loads((EVIDENCE / "economics/results.json").read_text())
STRICT = json.loads((EVIDENCE / "strategy/results.json").read_text())
RUNS = {**HISTORY["runs"], "complex": STRICT["run"]}


def recommendations(scene, floor=None, deadline=None):
    from decimal import Decimal

    floor = RULES["accuracy_floor"] if floor is None else floor
    deadline = RULES["max_p95_ms"] if deadline is None else deadline
    options = []
    for key, run in RUNS.items():
        rows = [r for r in run["rows"] if r["scene"] == scene]
        count = len(rows)
        if not count:
            return {"options":[],"pick":None,"floor":floor,"deadline":deadline,"reason":"暂无同题实测数据"}
        times = sorted(r["ms"] for r in rows)
        latency = times[(95 * count - 1) // 100]
        correct = sum(r["correct"] for r in rows)
        calls = [r["usage"] for r in rows if r.get("usage")]
        missing = any(u.get("estimated_cny") is None for u in calls)
        fee = (
            None
            if missing
            else sum((Decimal(u["estimated_cny"]) for u in calls), Decimal(0))
        )
        reasons = []
        if missing or any("error" in r for r in rows):
            reasons.append("记录不完整")
        if any(not r["expected"] and r.get("status") == "pending" for r in rows):
            reasons.append("负例误送审")
        if correct / count < floor:
            reasons.append("正确率不足")
        if latency > deadline:
            reasons.append("耗时超限")
        options.append(
            {
                "key": key,
                "total": count,
                "correct": correct,
                "calls": len(calls),
                "p95": latency,
                "fee": None if missing else format(fee, "f"),
                "reasons": reasons,
            }
        )
    eligible = [x for x in options if not x["reasons"]]
    pick = (
        min(eligible, key=lambda x: (-x["correct"], Decimal(x["fee"]), x["p95"]))
        if eligible
        else None
    )
    return {
        "options": options,
        "pick": pick["key"] if pick else None,
        "floor": floor,
        "deadline": deadline,
    }


def replay(scene, previous, proposed):
    """Counterfactual projection only. Reuse recorded v1 decisions on model paths."""
    import decisions
    import triage

    policy = SCENES[scene]
    losses = []
    count = 0
    for n, (s, text, expected) in enumerate(HISTORY["cases"]):
        if s != scene:
            continue
        count += 1
        intent = decisions.interpret(s, policy, text)
        outcomes = []
        for config in (previous, proposed):
            route = triage.route(config, text, intent, intent["intent"] == "request")[
                "path"
            ]
            if route == "model":
                row = RUNS["model"]["rows"][n]
                if (
                    row["case"] != n + 1
                    or row["scene"] != scene
                    or row["expected"] != expected
                    or "error" in row
                ):
                    raise ValueError("回放依据缺失或不一致")
                actual = row["actual"]
            elif route == "rules":
                actual = [policy["tool"], *intent["extras"]]
            else:
                actual = None
            outcomes.append(actual == expected)
        if outcomes == [True, False]:
            losses.append({"case": n + 1, "text": text})
    rows = check(scene, proposed)
    return {
        "rows": rows,
        "total": count,
        "losses": losses,
        "passed": not losses and all(r["passed"] for r in rows),
    }
