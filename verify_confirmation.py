"""Replay frozen requests; explicit simulated owner decisions never vote."""

import hashlib
import json
import os
import sys
from pathlib import Path

import model_checks
from benchmark_routing import ROUTES
from verify_challenge import assess, cases
from verify_reliability import isolated, require, server

ROOT = Path(__file__).parent / "experiments/confirmation"
DIGEST = "804f751b29ffa74dad82753528c803a73763bdc0f8677f627d93bc17a36c68ca"


def unseen():
    raw = (ROOT / "unseen.json").read_bytes()
    require(hashlib.sha256(raw).hexdigest() == DIGEST, "changed unseen cases")
    return json.loads(raw)


def snapshot(job, call):
    trace = call("GET", f"/jobs/{job['id']}/trace")
    require(not job["attempts"] and not trace["receipts"], "unexpected execution")
    ctx = job["context"]
    return {
        "status": job["status"],
        "route": ctx["routing"]["path"],
        "question": ctx.get("question"),
        "actions": [k for k, _ in job["steps"]] if job["status"] == "pending" else [],
    }


def replay(call, scene, text, action, expected):
    job = call(
        "POST",
        "/jobs",
        body={"scenario": scene, "auto_plan": True, "text": text},
        status=201,
    )
    first = snapshot(job, call)
    intent = job["context"]["intent"]
    ask = (
        intent.get("field") == "correction"
        and first["route"] == "ask"
        and first["status"] == "held"
    )
    child = None
    if ask and action in ("confirm", "cancel"):
        reply = "确认办理" if action == "confirm" else "取消办理"
        linked = call("POST", f"/jobs/{job['id']}/clarify", body={"answer": reply})
        require(linked["context"]["parent"] == job["id"], "wrong parent")
        require(
            linked["text"] == (intent["candidate"] if action == "confirm" else reply),
            "wrong text",
        )
        child = snapshot(linked, call)
    correct = assess(expected, child or first) == "符合" and (
        action == "normal" or (action == "stop" and not ask) or child is not None
    )
    return {
        "first": first,
        "candidate": intent.get("candidate"),
        "semantic": intent.get("semantic"),
        "action": action,
        "child": child,
        "correct": correct,
    }


def run():
    extra = unseen()
    inventory = model_checks.identities(["qwen2.5:3b"])
    rows = []
    with isolated() as members:
        os.environ.update(
            AGENT_PLANNERS='{"default":"a"}',
            MODEL_ROUTES=json.dumps(ROUTES),
            AGENT_RULES_FIRST="1",
            AGENT_CONFIRM_INTENT="1",
            AGENT_SEMANTIC_HINT="1",
            AGENT_VERIFIER="",
            AGENT_VERIFIER_MODE="all",
            INFERENCE_TIMEOUT_SECONDS="60",
        )
        with server(members, timeout=100) as (call, _):
            for scene, kind, text, expected in cases():
                action = "confirm" if kind in ("错字", "双重否定") else "normal"
                rows.append(replay(call, scene, text, action, expected))
                print(len(rows), rows[-1]["correct"], file=sys.stderr, flush=True)
            for scene, text, action, goal in extra:
                expected = goal if action == "confirm" else "stop"
                rows.append(replay(call, scene, text, action, expected))
                print(len(rows), rows[-1]["correct"], file=sys.stderr, flush=True)
    require(model_checks.identities(inventory) == inventory, "model changed")
    return {
        "digest": DIGEST,
        "model": inventory["qwen2.5:3b"].removeprefix("sha256:")[:12],
        "rows": rows,
    }


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
