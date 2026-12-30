"""Read-only whole-plan comparison. Does not enqueue work or open user files."""

import json
import time
from collections import Counter
from math import ceil

import media_planning as planner

CONFIG = planner.RELEASE


def fixtures(include_challenge=True):
    return [
        case
        for name in (
            ["media_cases", "media_holdout", "media_fresh"]
            + (["media_challenge"] if include_challenge else [])
        )
        for case in json.loads((planner.ROOT / (name + ".json")).read_text())
    ]


def score(cases, candidate, model):
    usage = []
    latency = []
    correct = Counter()
    predictions = []
    for group, text, expected in cases:
        start = time.monotonic()
        actual, _ = planner.classify(
            text, "auto", usage, candidate=candidate, model=model
        )
        latency.append((time.monotonic() - start) * 1000)
        correct[group] += actual == expected
        predictions.append(actual)
    rates = CONFIG["simulated_cny_per_million"]
    missing = sum(any(x[k] is None for k in rates) for x in usage)
    tokens = {k: sum(x[k] or 0 for x in usage) for k in rates}
    return {
        "policy": CONFIG["candidate" if candidate else "stable"],
        "model": model or "rules",
        "correct": sum(correct.values()),
        "by_group": dict(correct),
        "calls": len(usage),
        "tokens": tokens,
        "missing": missing,
        "simulated_cny": None
        if missing
        else round(sum(tokens[k] * rates[k] for k in rates) / 1e6, 6),
        "elapsed_ms": round(sum(latency), 2),
        "p95_ms": round(sorted(latency)[ceil(0.95 * len(latency)) - 1], 2),
        "predictions": predictions,
    }


def compare(cases, model):
    before = score(cases, False, model)
    after = score(cases, True, model)
    errors = []
    lost = 0
    for i, ((group, _, expected), a, b) in enumerate(
        zip(cases, before.pop("predictions"), after.pop("predictions"), strict=True), 1
    ):
        if a == expected and b != expected:
            lost += 1
        if a != expected or b != expected:
            errors.append(
                {
                    "index": i,
                    "group": group,
                    "expected": expected,
                    "before": a,
                    "after": b,
                }
            )
    allowed = (
        lost <= CONFIG["max_regressions"]
        and after["correct"] >= before["correct"]
        and not any(
            (e["expected"] == "ask" or e["group"] in ("部门", "压力题"))
            and e["after"] != e["expected"]
            for e in errors
        )
    )
    return {
        "count": len(cases),
        "before": before,
        "after": after,
        "regressions": lost,
        "allowed": allowed,
        "differences": errors,
    }


if __name__ == "__main__":
    import sys

    print(
        json.dumps(
            [compare(fixtures(), name) for name in sys.argv[1:] or [""]],
            indent=2,
            ensure_ascii=False,
        )
    )
