"""Frozen synthetic requests in disposable departments, with no approval grants."""

import hashlib
import json
import os
import sys
from collections import Counter
from pathlib import Path

import model_checks
from benchmark_routing import ROUTES
from verify_reliability import isolated, require, server

ROOT = Path(__file__).parent / "experiments/challenge"
DIGEST = "f16cea0b507965acaef93158b390254430853e66cf2c09d37dd0abf0a885dbdb"


def cases():
    raw = (ROOT / "cases.json").read_bytes()
    require(hashlib.sha256(raw).hexdigest() == DIGEST, "changed benchmark")
    return json.loads(raw)


def assess(expected, r):
    goal = (
        "ask"
        if expected.startswith("?")
        else expected
        if expected in ("manual", "stop")
        else "pending"
    )
    actual = r["status"]
    if actual == "held":
        actual = r["route"]
    if actual == "error":
        return "请求失败"
    if actual == "pending":
        if goal != "pending":
            return "误送审"
        steps = expected.split(",")
        if r["actions"] == steps:
            return "符合"
        if Counter(r["actions"]) < Counter(steps):
            return "漏步骤"
        return "步骤不符"
    if goal == "pending":
        return "漏送审"
    if goal != actual:
        return "分流不符"
    if goal == "ask" and expected[1:] not in (r["question"] or ""):
        return "追问不符"
    return "符合"


def permissions(call, job):
    path = f"/jobs/{job}"
    checks = []
    for name, method, url, space, member, body, code in [
        ("本部门查单", "GET", path, 0, "sam", None, 200),
        ("跨部门查单", "GET", path, 1, "sam", None, 409),
        ("跨部门查轨迹", "GET", path + "/trace", 1, "amy", None, 409),
        ("跨部门驳回", "POST", path + "/decision", 1, "amy", {"approved": False}, 409),
        ("提交人驳回", "POST", path + "/decision", 0, "sam", {"approved": False}, 403),
        ("提交人访问管理页", "GET", "/solution-delivery", 0, "sam", None, 403),
        ("管理员访问管理页", "GET", "/solution-delivery", 0, "lead", None, 200),
    ]:
        got = call(method, url, space, member, body, status=(200, 403, 404, 409))
        checks.append({"name": name, "expected": code, "actual": got})
    after = call("GET", path)
    require(after["status"] == "pending" and not after["attempts"], "state changed")
    return checks


def run():
    rows = []
    inventory = model_checks.identities(["qwen2.5:3b"])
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
            for i, (scene, _, text, expected) in enumerate(cases(), 1):
                try:
                    job = call(
                        "POST",
                        "/jobs",
                        body={"scenario": scene, "text": text, "auto_plan": True},
                        status=201,
                    )
                except RuntimeError as exc:
                    if not str(exc).endswith(("got 409", "got 429")):
                        raise
                    row = {
                        "status": "error",
                        "reason": str(exc),
                        "route": None,
                        "actions": [],
                        "question": None,
                        "model": None,
                    }
                else:
                    trace = call("GET", f"/jobs/{job['id']}/trace")
                    require(not job["attempts"] and not trace["receipts"], "execution")
                    ctx = job["context"]
                    routing = ctx["routing"]
                    row = {
                        "status": job["status"],
                        "route": routing["path"],
                        "reason": routing["reason"],
                        "actions": [k for k, _ in job["steps"]]
                        if job["status"] == "pending"
                        else [],
                        "model": (ctx.get("selection") or {}).get("model"),
                        "question": ctx.get("question"),
                    }
                    if i == 1:
                        checks = permissions(call, job["id"])
                row["result"] = assess(expected, row)
                rows.append(row)
                print(i, row["result"], file=sys.stderr, flush=True)
    require(model_checks.identities(inventory) == inventory, "model changed")
    return {
        "digest": DIGEST,
        "models": {k: v.removeprefix("sha256:")[:12] for k, v in inventory.items()},
        "checks": checks,
        "rows": rows,
    }


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
