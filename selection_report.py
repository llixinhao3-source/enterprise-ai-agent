"""Recompute eligibility from paired raw job outcomes without invoking any model."""

import json
from decimal import Decimal
from pathlib import Path

import planning

BASE = Path(__file__).parent
ROOT = BASE / "experiments/selection"


def read(path):
    return json.loads(path.read_text())


def policy():
    existing = read(BASE / "business/strategy.json")
    return read(BASE / "business/selection.json") | {
        k: existing[k] for k in ("accuracy_floor", "max_p95_ms")
    }


def validate_cases(cases):
    catalog = read(BASE / "business/scenarios.json")
    if not cases or len({(s, t) for s, t, _ in cases}) != len(cases):
        raise ValueError("题目为空或重复")
    for i, (scene, text, expected) in enumerate(cases, 1):
        rule = catalog[scene]
        if expected is not None and (
            not expected
            or expected[0] != rule["tool"]
            or not any(term in text for term in rule["required"])
        ):
            raise ValueError(f"第 {i} 题主动作或必需信息不符合场景规则")


def outcome(expected, actual):
    if expected == actual:
        return "正确办理" if expected else "正确暂缓"
    if not expected:
        return "误送审批"
    return "步骤错误" if actual else "误拦"


def model_correct(row):
    """Compare the unreviewed planner decision with the expected extra actions."""
    actions = planning.choices(row["scene"])[row["choice"]]
    expected = row["expected"]
    return actions == (expected[1:] if expected else None)


def evaluate(rows, prices):
    counts = {}
    amount = Decimal(0)
    calls = tokens = 0
    for row in rows:
        label = outcome(row["expected"], row["actual"])
        counts[label] = counts.get(label, 0) + 1
        usage = row["usage"]
        if not usage:
            continue
        calls += 1
        rate = prices.get(usage["model"])
        if not rate:
            amount = None
        if any(usage.get(k) is None for k in ("input", "output")):
            amount = None
            tokens = None
        else:
            if tokens is not None:
                tokens += usage["input"] + usage["output"]
            if amount is not None:
                amount += (
                    sum(Decimal(rate[k]) * usage[k] for k in ("input", "output"))
                    / 1000000
                )
    times = sorted(r["ms"] for r in rows)
    return {
        "positive": sum(bool(r["expected"]) for r in rows),
        "negative": sum(not r["expected"] for r in rows),
        "negative_called": sum(bool(r["usage"]) and not r["expected"] for r in rows),
        "planner_correct": sum(model_correct(r) for r in rows if r["usage"]),
        "called_correct": sum(r["correct"] for r in rows if r["usage"]),
        "n": len(rows),
        "counts": counts,
        "correct": sum(counts.get(k, 0) for k in ("正确办理", "正确暂缓")),
        "p95": times[(95 * len(times) - 1) // 100],
        "calls": calls,
        "tokens": tokens,
        "cny": format(amount, "f") if amount is not None else None,
    }


def assess(name, pair, indices, prices, rules):
    passes = [[run[i] for i in indices] for run in pair]
    rounds = [evaluate(rows, prices) for rows in passes]
    stats = evaluate(passes[0] + passes[1], prices)
    changes = sum(a["actual"] != b["actual"] for a, b in zip(*passes, strict=True))
    reasons = []
    if len(indices) < rules["min_unique"] or not 0 < sum(
        bool(r["expected"]) for r in passes[0]
    ) < len(indices):
        reasons.append("题量或正负例不足")
    if any(s["correct"] / s["n"] < rules["accuracy_floor"] for s in rounds):
        reasons.append("准确率未达标")
    if stats["counts"].get("误送审批", 0) > rules["max_false_submissions"]:
        reasons.append("误送审批")
    if changes > rules["max_decision_changes"]:
        reasons.append("两轮结果不一致")
    if max(s["p95"] for s in rounds) > rules["max_p95_ms"]:
        reasons.append("响应超时限")
    if not all(s["calls"] for s in rounds) or stats["cny"] is None:
        reasons.append("调用或计价不完整")
    return {
        "model": name,
        "rounds": rounds,
        "changes": changes,
        "blocked": reasons,
        **stats,
    }


def report(data):
    cases = data["cases"]
    names = list(data["versions"])
    if len(names) != 2 or [r["model"] for r in data["runs"]] != names + names[::-1]:
        raise ValueError("需要两种模型按 ABBA 成对运行")
    validate_cases(cases)
    pairs = {name: [] for name in names}
    for run in data["runs"]:
        rows = run["rows"]
        name = run["model"]
        for i, ((scene, _, expected), row) in enumerate(
            zip(cases, rows, strict=True), 1
        ):
            if (
                "error" in row
                or row["ms"] < 0
                or bool(row["usage"]) != bool(row["choice"])
                or row["case"] != i
                or row["scene"] != scene
                or row["expected"] != expected
                or row["status"] != ("pending" if row["actual"] else "held")
                or row["correct"] != (row["actual"] == expected)
                or (
                    row["usage"]
                    and (
                        row["usage"]["model"] != name
                        or row["usage"]["refused"]
                        or row["prompt"] != "v1"
                    )
                )
            ):
                raise ValueError(f"第 {i} 题记录不完整或错配")
        pairs[name].append(rows)
    rules = policy()
    groups = {}
    for scene in ["*", *dict.fromkeys(s for s, _, _ in cases)]:
        ids = [i for i, c in enumerate(cases) if scene == "*" or c[0] == scene]
        models = [
            assess(n, pairs[n], ids, data["example_prices"], rules) for n in names
        ]
        eligible = [m for m in models if not m["blocked"]]
        winner = (
            min(eligible, key=lambda m: (Decimal(m["cny"]), m["p95"]))
            if eligible
            else None
        )
        groups[scene] = {
            "models": models,
            "candidate": winner["model"] if winner else None,
        }
    return {"policy": rules, "groups": groups}


if __name__ == "__main__":
    data = read(ROOT / "raw.json")
    if data["cases"] != read(ROOT / "cases.json"):
        raise ValueError("题库已变化，请重新评测")
    print(json.dumps(report(data), ensure_ascii=False, indent=2))
