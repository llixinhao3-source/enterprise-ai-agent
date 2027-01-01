"""Single-turn prompt evaluation through the same routing and audit as employee jobs."""

import json
import os
import time
from pathlib import Path

import model_gateway
import model_policy
import planning
import triage

ROOT = Path(__file__).parent / "experiments"
CASES = json.loads((ROOT / "routing/cases.json").read_text()) + json.loads(
    (ROOT / "regression/holdout.json").read_text()
)


def extend(scene, items, *, preview=False):
    choices = planning.choices(scene)
    existing = {r["text"]: r["expected"] for r in items}
    for name, text, actions in CASES:
        if scene != name:
            continue
        label = next(
            k for k, v in choices.items() if v == (actions[1:] if actions else None)
        )
        if text in existing:
            if not preview and existing[text] != label:
                raise ValueError("人工标注与分流回归题冲突，请复核")
            continue
        items.append({"text": text, "expected": label, "job": None})
        existing[text] = label
    return items


def binding(db, scene):
    policy = model_policy.current(db, scene)
    routes = model_gateway.routes()
    names = {policy["simple"], policy["complex_route"]}
    if any(k not in routes or len(routes[k]) != 1 for k in names):
        raise ValueError("分流评测要求每条路由绑定一个已登记模型")
    if (
        triage.current(db, scene)["enabled"]
        or os.getenv("LOCAL_MODEL")
        or os.getenv("INFERENCE_ESCALATE_SIMPLE") == "1"
    ):
        raise ValueError("分流对照请关闭规则直送、独立模型复核和跨路由切换")
    return {k: routes[k][0] for k in sorted(names)}


def score(scene, target, items):
    import service

    times, misses = [], []
    choices = planning.choices(scene)
    counts = {}
    for i, row in enumerate(items, 1):
        start = time.perf_counter()
        _, _, verdict, (_, steps), ctx, _ = service.propose(
            scene,
            row["text"],
            auto_plan=True,
            prepare_only=True,
            eval_prompt=target["prompt"],
        )
        times.append(round((time.perf_counter() - start) * 1000, 2))
        if ctx["selection"]:
            if (
                not ctx["model_route"]
                or ctx["selection"].get("prompt") != target["prompt"]
            ):
                raise ValueError("分流策略发生变化")
            alias = ctx["model_route"]["alias"]
            counts[alias] = counts.get(alias, 0) + 1
        actions = [k for k, _ in steps][1:] if verdict == "pass" else None
        actual = next(k for k, v in choices.items() if v == actions)
        if actual != row["expected"]:
            misses.append(
                {
                    "number": i,
                    "job": row["job"],
                    "expected": row["expected"],
                    "actual": actual,
                }
            )
    return {
        **target,
        "correct": len(items) - len(misses),
        "misses": misses,
        "routes": counts,
        "p95_ms": sorted(times)[(95 * len(times) - 1) // 100],
    }
