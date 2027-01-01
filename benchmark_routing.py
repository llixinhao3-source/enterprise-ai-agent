"""Paired, rotated planner comparison. Never approve or execute business tools."""

import json
import os
import statistics
import sys
import tempfile
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

import model_gateway
import model_policy
import service
import triage

ROOT = Path(__file__).parent / "experiments/routing"
MODELS = json.loads(
    (Path(__file__).parent / "business/evaluation_models.json").read_text()
)
ROUTES = {
    alias: [{"protocol": "ollama", "model": config["model"]}]
    for alias, config in MODELS.items()
}
PRICES = {config["model"]: config["example_price"] for config in MODELS.values()}


def summarize(rows):
    times = [r["planning_ms"] for r in rows if "planning_ms" in r]
    calls = [r["usage"] for r in rows if r.get("usage")]
    return {
        "correct": sum(r["correct"] for r in rows),
        "total": len(rows),
        "positive_correct": sum(r["correct"] for r in rows if r["expected"]),
        "negative_correct": sum(r["correct"] for r in rows if not r["expected"]),
        "errors": sum("error" in r for r in rows),
        "calls": len(calls),
        "input": sum(c["input"] for c in calls),
        "output": sum(c["output"] for c in calls),
        "estimated_cny": str(sum(Decimal(c["estimated_cny"]) for c in calls)),
        "median_planning_ms": statistics.median(times) if times else None,
    }


def run(hybrid=False, challenge=False):
    cases = json.loads(
        (ROOT / ("challenge_cases.json" if challenge else "cases.json")).read_text()
    )
    modes = ["hybrid"] if hybrid else ["a", "b", "adaptive"]
    if challenge:
        modes = ["a", "b", "adaptive", "hybrid"]
    samples = {m: [] for m in modes}
    with (
        tempfile.TemporaryDirectory() as tmp,
        patch.dict(
            os.environ,
            LOCAL_MODEL="",
            AGENT_RAG="tags",
            RAG_PYTHON="",
            MODEL_ROUTES=json.dumps(ROUTES),
            MODEL_PRICES=json.dumps(PRICES),
            AGENT_PLANNERS=json.dumps({"default": "a"}),
        ),
    ):
        for m in modes:
            os.environ["TASK_DB"] = tmp + "/" + m + ".db"
            with service.database() as db:
                for scenario in service.SCENARIOS:
                    if m == "hybrid":
                        triage.save(
                            db,
                            scenario,
                            0,
                            True,
                            triage.DEFAULTS["direct"][scenario],
                            [],
                        )
                    model_policy.save(
                        db,
                        scenario,
                        0,
                        "a" if m in ("hybrid", "adaptive") else m,
                        "b" if m in ("hybrid", "adaptive") else m,
                    )
        for i, (scenario, text, expected) in enumerate(cases):
            for mode in modes[i % len(modes) :] + modes[: i % len(modes)]:
                os.environ["TASK_DB"] = tmp + "/" + mode + ".db"
                row = {"case": i + 1, "expected": expected, "correct": False}
                try:
                    j = service.inspect_job(
                        service.propose(scenario, text, auto_plan=True)
                    )
                except (model_gateway.ModelError, service.WorkerUnavailable) as exc:
                    row["error"] = type(exc).__name__
                else:
                    if j["attempts"]:
                        raise RuntimeError("Unexpected execution")
                    ctx = j["context"]
                    actual = (
                        [step[0] for step in j["steps"]]
                        if j["status"] == "pending"
                        else None
                    )
                    row.update(
                        actual=actual,
                        status=j["status"],
                        correct=expected == actual
                        and j["status"] in ("pending", "held"),
                        route=ctx["model_route"],
                        **(
                            {"path": ctx["routing"]["path"]} if mode == "hybrid" else {}
                        ),
                        planning_ms=ctx["trace"]["planning_ms"],
                        usage=ctx["usage"][-1] if ctx["usage"] else None,
                    )
                samples[mode].append(row)
                print(i + 1, mode, row["correct"], row.get("planning_ms"), flush=True)
        return {
            "routes": ROUTES,
            "illustrative_cny_per_million": PRICES,
            "summary": {k: summarize(v) for k, v in samples.items()},
            "samples": samples,
        }


if __name__ == "__main__":
    hybrid = "--hybrid" in sys.argv
    challenge = "--challenge" in sys.argv
    result = run(hybrid, challenge)
    (
        ROOT
        / ("challenge.json" if challenge else "hybrid.json" if hybrid else "local.json")
    ).write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n")
    print(result["summary"])
