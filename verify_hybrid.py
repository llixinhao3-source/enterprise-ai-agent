"""Exercise rule routing and model fallback without voting or tool execution."""

import json
import os
from pathlib import Path

import model_checks
from benchmark_routing import ROUTES
from verify_inference import CASES
from verify_reliability import isolated, require, server

ROOT = Path(__file__).parent / "experiments"
NEW = json.loads((ROOT / "hybrid/new.json").read_text())


def score(expected, status, actions, route, question):
    if isinstance(expected, str):
        return status == "held" and route == "ask" and expected in (question or "")
    if expected is None:
        return status == "held" and route == "stop"
    return status == "pending" and actions == expected


def run():
    baseline = json.loads((ROOT / "collaboration/results.json").read_text())
    require(CASES == baseline["cases"], "changed cases")
    versions = model_checks.identities(["qwen2.5:3b"])
    digest = versions["qwen2.5:3b"].removeprefix("sha256:")[:12]
    require(digest == baseline["models"]["qwen2.5:3b"], "changed model")
    rows = []
    with isolated() as members:
        os.environ.update(
            AGENT_PLANNERS='{"default":"a"}',
            MODEL_ROUTES=json.dumps(ROUTES),
            AGENT_RULES_FIRST="1",
            AGENT_VERIFIER="",
            AGENT_VERIFIER_MODE="all",
            INFERENCE_TIMEOUT_SECONDS="60",
        )
        with server(members, timeout=100) as (call, _):
            for i, (scene, text, expected) in enumerate(CASES + NEW):
                job = call(
                    "POST",
                    "/jobs",
                    body={"scenario": scene, "text": text, "auto_plan": True},
                    status=201,
                )
                trace = call("GET", f"/jobs/{job['id']}/trace")
                require(not job["attempts"] and not trace["receipts"], "execution")
                ctx = job["context"]
                path = ctx["routing"]["path"]
                status = job["status"]
                actions = [k for k, _ in job["steps"]] if status == "pending" else []
                question = ctx.get("question")
                rows.append(
                    {
                        "group": "original" if i < len(CASES) else "new",
                        "scene": scene,
                        "text": text,
                        "expected": expected,
                        "status": status,
                        "actions": actions,
                        "route": path,
                        "question": question,
                        "selection": ctx.get("selection"),
                        "reason": ctx["routing"]["reason"],
                        "correct": score(expected, status, actions, path, question),
                    }
                )
    require(versions == model_checks.identities(versions), "model changed")
    return {"model": "qwen2.5:3b", "digest": digest, "rows": rows}


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
