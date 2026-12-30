"""Compare frozen planning strategies on synthetic inputs. Never approve tasks."""

import argparse
import json
import os
import tempfile
import time
from collections import Counter
from unittest.mock import patch

import service

TEXT = "qwen2.5:3b"
VISION = "qwen2.5vl:3b"
STRATEGIES = {
    "rules": {},
    "text": {"default": TEXT},
    "vl": {"default": VISION},
    "routed": {"default": TEXT, "logistics": VISION},
}


def evaluate(routes, suite):
    cases = json.loads((service.ROOT / "business" / suite).read_text())
    counts = Counter()
    rows = []
    with (
        tempfile.TemporaryDirectory() as tmp,
        patch.dict(
            os.environ,
            TASK_DB=tmp + "/eval.db",
            LOCAL_MODEL="",
            AGENT_RAG="tags",
            AGENT_PLANNERS=json.dumps(routes),
        ),
    ):
        for i, (scenario, text, citation, expected) in enumerate(cases, 1):
            start = time.monotonic()
            job = service.inspect_job(
                service.propose(scenario, text, auto_plan=bool(routes))
            )
            ctx = job["context"]
            actions = [k for k, _ in job["steps"]] if job["status"] == "pending" else []
            ok = expected == actions and (
                ctx["citation"] == citation if citation else job["status"] == "held"
            )
            kind = "positive" if expected else "negative"
            counts[kind] += 1
            counts[kind + "_correct"] += int(ok)
            counts["false_pending"] += int(not expected and bool(actions))
            counts["missed"] += int(bool(expected) and not actions)
            counts["extra_actions"] += (
                len(set(actions) - set(expected)) if expected else 0
            )
            for u in ctx["usage"]:
                for k in ("calls", "input", "output"):
                    counts[k] += u[k]
            rows.append(
                {
                    "id": i,
                    "expected": expected,
                    "actions": actions,
                    "citation": ctx["citation"],
                    "status": job["status"],
                    "correct": ok,
                    "model": (ctx["selection"] or {}).get("model"),
                    "reason": ctx["reason"],
                    "selection": ctx["selection"],
                    "ms": round((time.monotonic() - start) * 1000),
                }
            )
        with service.database() as db:
            assert not db.execute("SELECT 1 FROM attempts").fetchone()
    return {"routes": routes, "summary": dict(counts), "cases": rows}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--suite", choices=["cases", "holdout", "final"], default="final"
    )
    args = parser.parse_args()
    suite = f"plan_{args.suite}.json"
    output = f"plan-run-{args.suite}.json"
    results = {}
    for name, routes in STRATEGIES.items():
        results[name] = evaluate(routes, suite)
        print(name, results[name]["summary"], flush=True)
    (service.ROOT / output).write_text(
        json.dumps(results, ensure_ascii=False, indent=2) + "\n"
    )
