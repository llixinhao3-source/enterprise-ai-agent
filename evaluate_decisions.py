"""Run this file under either checkout, with the same CSV and Ollama models."""

import argparse
import csv
import json
import os
import tempfile
import time
from collections import Counter
from decimal import Decimal
from pathlib import Path
from unittest.mock import patch

import service


def score(row, job):
    ctx = job["context"]
    status = job["status"]
    answer = (
        "manual"
        if (ctx.get("routing") or {}).get("path") == "manual"
        else "ask"
        if status == "held" and ctx.get("question")
        else status
    )
    actions = "+".join(k for k, _ in job["steps"]) if status == "pending" else ""
    correct = answer == row["expected"]
    field = (ctx.get("intent") or {}).get("field")
    if answer == "ask":
        correct = correct and field == row["field"]
    if answer == "pending":
        correct = (
            correct and actions == row["steps"] and ctx["citation"] == row["citation"]
        )
    return {
        "actual": answer,
        "field": field,
        "correct": correct,
        "actions": actions,
        "citation": ctx["citation"],
        "reason": ctx["reason"],
        "question": ctx.get("question"),
        "selection": ctx["selection"],
    }


def run(path, mode):
    routes = {"default": "qwen2.5:3b"}
    if mode in ("routed", "hybrid"):
        routes["logistics"] = "qwen2.5vl:3b"
    if mode == "rules":
        routes = {"default": "offline-rules"}
    with open(path, encoding="utf8") as f:
        cases = list(csv.DictReader(f))
    n = {
        "decision_check.csv": 20,
        "transfer.csv": 24,
        "paired.csv": 24,
        "fresh.csv": 16,
        "final63.csv": 12,
    }.get(path.name, 100)
    if len({r["text"] for r in cases}) != n or len(cases) != n:
        raise ValueError(f"Expected {n} distinct requests")
    if Counter(r["expected"] for r in cases) != Counter(
        pending=n // 2, ask=n // 4, held=n // 4
    ):
        raise ValueError("Invalid class balance")
    rows = []
    counts = Counter(calls=0, input=0, output=0)
    times = []
    inference = []
    dispatch = service.dispatch

    def measure(role, data):
        if role != "selector":
            return dispatch(role, data)
        if mode == "rules":
            from planning import choices

            choice = next(
                k for k, v in choices(data["scenario"]).items() if v == data["extras"]
            )
            return {"choice": choice, "usage": []}
        t = time.perf_counter()
        result = dispatch(role, data)
        inference.append(round(1000 * (time.perf_counter() - t)))
        return result

    cost = Decimal(0)
    with (
        tempfile.TemporaryDirectory() as tmp,
        patch.object(service, "dispatch", side_effect=measure),
        patch.dict(
            os.environ,
            TASK_DB=tmp + "/eval.db",
            LOCAL_MODEL="",
            AGENT_RAG="tags",
            AGENT_PLANNERS=json.dumps(routes),
            GEN_INPUT_CNY_PER_M="1",
            GEN_OUTPUT_CNY_PER_M="2",
        ),
    ):
        if mode == "hybrid":
            import triage

            with service.database() as db:
                for name, words in triage.DEFAULTS["direct"].items():
                    triage.save(db, name, 0, True, words, [])
        for i, r in enumerate(cases, 1):
            t = time.perf_counter()
            job = service.inspect_job(
                service.propose(r["scenario"], r["text"], auto_plan=True)
            )
            ms = round(1000 * (time.perf_counter() - t))
            times.append(ms)
            result = score(r, job)
            expected = r["expected"]
            counts[expected + "_correct"] += int(result["correct"])
            counts["correct"] += int(result["correct"])
            counts["false_pending"] += int(
                expected != "pending" and result["actual"] == "pending"
            )
            counts["wrong_plan"] += int(
                expected == "pending"
                and result["actual"] == "pending"
                and not result["correct"]
            )
            usage = job["context"]["usage"]
            for u in usage:
                for k in ["calls", "input", "output"]:
                    counts[k] += u[k]
                cost += Decimal(u["estimated_cny"])
            rows.append(
                dict(
                    routing=job["context"].get("routing"),
                    selector_ms=inference[-1] if usage else None,
                    id=i,
                    expected=expected,
                    ms=ms,
                    usage=usage,
                    **result,
                )
            )
            if i % 20 == 0:
                print(i, flush=True)
        with service.database() as db:
            if db.execute("SELECT 1 FROM attempts").fetchone():
                raise RuntimeError("Unexpected execution")
    return {
        "routes": routes,
        "summary": dict(
            counts,
            p50_ms=sorted(times)[n // 2 - 1],
            p95_ms=sorted(times)[(95 * n - 1) // 100],
            total_ms=sum(times),
            selector_p50_ms=sorted(inference)[(len(inference) - 1) // 2]
            if inference
            else None,
            selector_p95_ms=sorted(inference)[(95 * len(inference) - 1) // 100]
            if inference
            else None,
            simulated_cny=str(cost),
        ),
        "cases": rows,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--mode", choices=["text", "routed", "rules", "hybrid"], default="routed"
    )
    parser.add_argument("--output", default="decision-run.json")
    parser.add_argument(
        "--check", action="store_true", help="Use the separate 20 prompts"
    )
    parser.add_argument("--transfer", action="store_true")
    parser.add_argument("--fresh", action="store_true")
    parser.add_argument("--final", action="store_true")
    args = parser.parse_args()
    suite = "decision_check.csv" if args.check else "decisions.csv"
    if args.transfer:
        suite = "transfer.csv"
    if args.fresh:
        suite = "fresh.csv"
    if args.final:
        suite = "final63.csv"
    result = run(service.ROOT / "business" / suite, args.mode)
    print(result["summary"])
    Path(args.output).write_text(
        json.dumps(result, ensure_ascii=False, indent=1) + "\n"
    )
