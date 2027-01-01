"""Compare one planner with a veto-only second model using synthetic HTTP tasks."""

import argparse
import json
import os
import statistics
import sys
from decimal import Decimal
from time import perf_counter

import model_checks
from benchmark_routing import PRICES, ROUTES
from verify_inference import CASES
from verify_reliability import isolated, require, server


def run_mode(verifier, cases=CASES, *, selective=False):
    with isolated() as members:
        os.environ.update(
            AGENT_PLANNERS='{"default":"a"}',
            AGENT_VERIFIER=verifier,
            AGENT_VERIFIER_MODE="selective" if selective else "all",
            VERIFIER_TIMEOUT_SECONDS="12",
            INFERENCE_FAILURE_THRESHOLD="1" if selective else "3",
            INFERENCE_COOLDOWN_SECONDS="60" if selective else "30",
            MODEL_ROUTES=json.dumps(ROUTES),
            MODEL_PRICES=json.dumps(PRICES),
            INFERENCE_TIMEOUT_SECONDS="60",
        )
        rows = []
        with server(members, timeout=150) as (call, _):
            for index, (scene, text, expected) in enumerate(cases, 1):
                start = perf_counter()
                try:
                    job = call(
                        "POST",
                        "/jobs",
                        body={"scenario": scene, "text": text, "auto_plan": True},
                        status=201,
                    )
                except RuntimeError as err:
                    code = str(err).split()[-1]
                    if code not in ("409", "429"):
                        raise
                    job = {"detail": "HTTP " + code}
                elapsed = round(1000 * (perf_counter() - start), 2)
                if "detail" in job:
                    rows.append(
                        {
                            "case": index,
                            "status": "error",
                            "actual": None,
                            "correct": False,
                            "choice": None,
                            "verification": None,
                            "reason": job["detail"],
                            "ms": elapsed,
                            "stages": [],
                        }
                    )
                    print(
                        verifier or "single",
                        index,
                        job["detail"],
                        elapsed,
                        file=sys.stderr,
                        flush=True,
                    )
                    continue
                ctx = job["context"]
                trace = call("GET", f"/jobs/{job['id']}/trace")
                require(
                    not job["attempts"]
                    and not trace["receipts"]
                    and job["status"] in ("pending", "held"),
                    "unexpected write",
                )
                actual = (
                    [k for k, _ in job["steps"]] if job["status"] == "pending" else None
                )
                check = ctx.get("verification")
                schedule = ctx.get("schedule") or {}
                if (
                    verifier
                    and actual
                    and not (
                        selective
                        and schedule.get("state") == "skipped"
                        and not schedule["reasons"]
                    )
                ):
                    require(check and check["passed"], "missing verification")
                rows.append(
                    {
                        "case": index,
                        "status": job["status"],
                        "actual": actual,
                        "correct": actual == expected,
                        "choice": (ctx["selection"] or {}).get("choice"),
                        "verification": check,
                        **({"schedule": schedule} if selective else {}),
                        "reason": ctx["reason"],
                        "ms": elapsed,
                        "stages": trace["trace"]["stages"],
                    }
                )
                print(
                    verifier or "single",
                    index,
                    job["status"],
                    schedule.get("state", ""),
                    elapsed,
                    file=sys.stderr,
                    flush=True,
                )
            resources = call("GET", "/resources", member="lead")
            totals = resources["totals"]
            calls = [u for entry in resources["audit"] for u in entry.get("rows", [])]
            require(
                totals["tokens"] == sum(u["input"] + u["output"] for u in calls),
                "token mismatch",
            )
            require(
                Decimal(totals["known_cny"])
                == sum(Decimal(u["estimated_cny"]) for u in calls),
                "price mismatch",
            )
            return {
                "correct": sum(r["correct"] for r in rows),
                "calls": len(calls),
                "errors": sum(r["status"] == "error" for r in rows),
                "unknown_calls": totals["unknown"],
                "median_ms": round(statistics.median(r["ms"] for r in rows), 2),
                "totals": totals,
                "routes": resources["inference"]["routes"],
                "rows": rows,
            }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--smoke",
        action="store_true",
        help="Run only the training case through both models",
    )
    args = parser.parse_args()
    versions = model_checks.identities(PRICES)
    if args.smoke:
        sample = run_mode("b", CASES[1:2])
        print(
            json.dumps(
                {"cases": CASES[1:2], "paired": sample}, ensure_ascii=False, indent=2
            )
        )
        require(
            sample["correct"] == 1 and sample["calls"] == 2,
            "dual-model smoke test failed",
        )
        raise SystemExit(0)
    results = {
        name: run_mode(alias) for name, alias in [("single", ""), ("paired", "b")]
    }
    require(model_checks.identities(PRICES) == versions, "model changed")
    print(
        json.dumps(
            {
                "models": {
                    m: v.removeprefix("sha256:")[:12] for m, v in versions.items()
                },
                "prices": PRICES,
                "cases": CASES,
                **results,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
