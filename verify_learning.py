"""Synthetic, department-isolated HTTP sequence. No approvals of business tasks."""

import json
import os
from pathlib import Path

from fastapi.testclient import TestClient

from api import app
from verify_reliability import SPACES, isolated, require

ROOT = Path(__file__).parent / "experiments/confirmation"


def run():
    source = json.loads((ROOT / "paraphrases.json").read_text())[1][1]
    with isolated() as members, TestClient(app) as client:
        os.environ.update(
            AGENT_CONFIRM_INTENT="1",
            AGENT_SEMANTIC_HINT="0",
            AGENT_RULES_FIRST="1",
            AGENT_PLANNERS='{"default":"a"}',
            AGENT_VERIFIER="",
        )

        def call(who, method, path, body=None, code=200, space=0):
            key = next(iter(members[SPACES[space]][who].values()))
            r = client.request(
                method, path, json=body, headers={"Authorization": "Bearer " + key}
            )
            require(
                r.status_code == code, f"{method} {path} {r.status_code} {r.text[:140]}"
            )
            return r.json()

        def submit(text=source, space=0):
            j = call(
                "sam",
                "POST",
                "/jobs",
                {"scenario": "support", "text": text, "auto_plan": True},
                201,
                space,
            )
            require(not j["attempts"] and j["status"] == "held", "unexpected approval")
            return j

        url = "/learning/support"
        first = submit()

        def mark(j, who="sam", code=200, label="missed"):
            return call(
                who, "POST", f"/jobs/{j['id']}/intent-report", {"label": label}, code
            )

        mark(first, "other", 409)
        mark(first)
        signals = call("amy", "GET", url)["items"][0]

        def preview(j):
            return call("amy", "GET", url + "?job=" + str(j["id"]))

        def decide(j, action, who, code=200):
            return call(
                who,
                "PUT",
                url,
                {
                    "job": j["job"],
                    "revision": j["revision"],
                    "token": j["token"],
                    "action": action,
                },
                code,
            )

        bad = submit(source + "，作废")
        mark(bad)
        blocked = preview(bad)
        require(not blocked["passed"], "withdrawal accepted")
        decide(blocked, "approve", "amy", 409)
        good = preview(first)
        require(good["passed"], "replay failed")
        decide(good, "publish", "lead", 409)
        decide(good, "approve", "sam", 403)
        decide(good, "approve", "amy")
        require(preview(first)["approved"], "review missing")
        mark(first, label="correct")
        decide(good, "publish", "lead", 409)
        mark(first)
        good = preview(first)
        decide(good, "publish", "lead", 409)
        decide(good, "approve", "amy")
        published = decide(good, "publish", "lead")
        decide(good, "publish", "lead", 409)
        after = submit()
        other = submit(space=1)
        cancel = call(
            "sam", "POST", f"/jobs/{after['id']}/clarify", {"answer": "取消办理"}
        )
        require(cancel["status"] == "held" and not cancel["attempts"], "cancel failed")
        require(
            any("取消办理" in r["tags"] for r in call("lead", "GET", url)["items"]),
            "missing cancellation",
        )
        rollback = call("lead", "PUT", url, {"revision": 1, "action": "rollback"})
        require(not call("lead", "GET", url)["can_rollback"], "repeated rollback")
        restored = submit()
        paths = [
            j["context"]["routing"]["path"] for j in (first, after, other, restored)
        ]
        require(paths == ["stop", "ask", "stop", "stop"], str(paths))
        return {
            "text": source,
            "paths": paths,
            "candidate": after["context"]["intent"]["candidate"],
            "prompt": signals["prompt"],
            "phrase": signals["phrase"],
            "checks": good["checked"],
            "blocked": blocked["failed"],
            "published": published,
            "rollback": rollback,
        }


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
