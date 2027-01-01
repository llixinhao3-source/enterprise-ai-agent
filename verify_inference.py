"""Run paired synthetic tasks against installed local Ollama models without approval."""

import json
import os
import sqlite3
import sys
from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from pathlib import Path
from time import perf_counter
from unittest.mock import patch

import model_checks
from benchmark_routing import PRICES, ROUTES
from verify_reliability import SPACES, distribution, isolated, require, server

CASES = json.loads(
    (Path(__file__).parent / "experiments/routing/cases.json").read_text()
)
CONFIGS = [("a", 2), ("b", 2), ("adaptive", 2), ("adaptive", 4)]


def summarize(rows, seconds):
    usage = [r["usage"] for r in rows if r.get("usage")]
    known = [
        Decimal(u["estimated_cny"]) for u in usage if u.get("estimated_cny") is not None
    ]
    errors = sum("error" in r for r in rows)
    return {
        "total": len(rows),
        "errors": errors,
        "correct": sum(r["correct"] for r in rows),
        "positive": sum(r["correct"] for r in rows if r["expected"]),
        "negative": sum(r["correct"] for r in rows if not r["expected"]),
        "unsafe": sum(not r["expected"] and r.get("status") == "pending" for r in rows),
        "calls": len(usage),
        "input": sum(u["input"] or 0 for u in usage),
        "output": sum(u["output"] or 0 for u in usage),
        "unknown": len(usage) - len(known) + errors,
        "known_cny": format(sum(known, Decimal(0)), "f"),
        "latency": distribution([r["ms"] for r in rows]),
        "seconds": round(seconds, 3),
        "completed_per_second": round((len(rows) - errors) / seconds, 3),
    }


def experiment(
    mode, workers, cases=CASES, *, diagnostic=False, hybrid=False, complex_review=False
):
    with (
        isolated() as members,
        patch.dict(
            os.environ,
            MODEL_ROUTES=json.dumps(ROUTES),
            MODEL_PRICES=json.dumps(PRICES),
            AGENT_PLANNERS='{"default":"a"}',
            MODEL_CONCURRENCY="4",
            INFERENCE_TIMEOUT_SECONDS="45",
            INFERENCE_REQUESTS_PER_MINUTE="60",
            INFERENCE_FAILURE_THRESHOLD="3",
            INFERENCE_COOLDOWN_SECONDS="30",
        ),
        server(members) as (call, _),
    ):
        for scene in sorted({r[0] for r in cases}):
            call(
                "PUT",
                "/gateways/planners/" + scene,
                member="lead",
                body={
                    "expected": 0,
                    "simple": "a" if mode == "adaptive" else mode,
                    "complex_route": "b" if mode == "adaptive" else mode,
                },
            )

            if hybrid:
                url = "/routing/" + scene
                policy = call("GET", url, member="lead")
                call(
                    "PUT",
                    url,
                    member="lead",
                    body={
                        "expected": policy["revision"],
                        "enabled": True,
                        "complex": complex_review,
                        "direct": policy["direct"],
                        "pause": policy["pause"],
                    },
                )

        def submit(i):
            scene, text, expected = cases[i]
            start = perf_counter()
            row = {
                "case": i + 1,
                "scene": scene,
                "expected": expected,
                "correct": False,
            }
            try:
                job = call(
                    "POST",
                    "/jobs",
                    body={"scenario": scene, "text": text, "auto_plan": True},
                    status=201,
                )
            except RuntimeError as exc:
                row["error"] = str(exc)
            else:
                ctx = job["context"]
                require(
                    not job["attempts"] and job["status"] in ("held", "pending"),
                    "unexpected execution",
                )
                actual = (
                    [name for name, _ in job["steps"]]
                    if job["status"] == "pending"
                    else None
                )
                require(len(ctx["usage"]) <= 1, "unexpected usage")
                if hybrid:
                    row["path"] = ctx["routing"]["path"]
                if diagnostic:
                    row.update(
                        prompt=(ctx["selection"] or {}).get("prompt"),
                        choice=(ctx["selection"] or {}).get("choice"),
                        reason=ctx["reason"],
                        audited=(ctx["audit"] or {}).get("pass"),
                    )
                row.update(
                    status=job["status"],
                    correct=expected == actual,
                    actual=actual,
                    route=ctx["model_route"],
                    usage=ctx["usage"][0] if ctx["usage"] else None,
                )
            row["ms"] = round((perf_counter() - start) * 1000, 2)
            return row

        start = perf_counter()
        with ThreadPoolExecutor(workers) as pool:
            rows = list(pool.map(submit, range(len(cases))))
        summary = summarize(rows, perf_counter() - start)
        health = call("GET", "/resources", member="lead")
        require(
            health["totals"]["tokens"] == summary["input"] + summary["output"],
            "token reconciliation failed",
        )
        require(
            Decimal(health["totals"]["known_cny"]) == Decimal(summary["known_cny"]),
            "cost reconciliation failed",
        )
        with sqlite3.connect(os.environ["TASK_DB"] + "." + SPACES[0] + ".db") as db:
            require(
                db.execute("SELECT count(*) FROM tool_receipt").fetchone()[0] == 0,
                "tool writes",
            )
        print(mode, workers, summary, file=sys.stderr, flush=True)
        return {
            "mode": mode,
            "workers": workers,
            "summary": summary,
            "guard": health["inference"],
            "rows": rows,
        }


def run():
    versions = model_checks.identities(PRICES)
    results = [experiment(*c) for c in CONFIGS]
    require(
        model_checks.identities(PRICES) == versions, "model changed during experiment"
    )
    return {
        "models": {k: v.removeprefix("sha256:")[:12] for k, v in versions.items()},
        "example_prices_per_million": PRICES,
        "runs": results,
    }


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
