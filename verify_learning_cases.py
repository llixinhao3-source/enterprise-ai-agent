"""Revisit the five held examples with separate, simulated role decisions."""

import json
import os

from fastapi.testclient import TestClient

from api import app
from benchmark_routing import ROUTES
from verify_learning import ROOT
from verify_reliability import SPACES, isolated, require


def run():
    samples = json.loads((ROOT / "paraphrases.json").read_text())
    history = json.loads((ROOT / "paraphrase-results.json").read_text())
    records = []
    with isolated() as members, TestClient(app) as c:
        os.environ.update(
            MODEL_ROUTES=json.dumps(ROUTES),
            AGENT_RULES_FIRST="1",
            AGENT_CONFIRM_INTENT="1",
            AGENT_SEMANTIC_HINT="0",
            AGENT_PLANNERS='{"default":"a"}',
            AGENT_VERIFIER="",
        )

        def call(name, method, url, body=None):
            token = next(iter(members[SPACES[0]][name].values()))
            r = c.request(
                method, url, headers={"Authorization": "Bearer " + token}, json=body
            )
            require(
                r.status_code in (200, 201), f"{url} {r.status_code} {r.text[:100]}"
            )
            return r.json()

        for n, ((scene, text, tool), old) in enumerate(
            zip(samples, history, strict=True), 1
        ):
            if old["correct"]:
                continue
            payload = {"scenario": scene, "text": text, "auto_plan": True}
            job = call("sam", "POST", "/jobs", payload)
            require(
                job["status"] == "held" and not job["attempts"],
                "original should be held",
            )
            key = job["id"]
            call("sam", "POST", f"/jobs/{key}/intent-report", {"label": "missed"})
            path = f"/learning/{scene}"
            info = call("amy", "GET", path)
            item = next(i for i in info["items"] if i["job"] == key)
            record = {
                "case": n,
                "scene": scene,
                "source": text,
                "phrase": item["phrase"],
                "candidate": None,
                "status": "held",
            }
            records.append(record)
            if not item["phrase"]:
                continue
            run = call("amy", "GET", path + f"?job={key}")
            require(run["passed"], "regression rejected")
            for actor, action in [("amy", "approve"), ("lead", "publish")]:
                call(
                    actor,
                    "PUT",
                    path,
                    {
                        "job": key,
                        "action": action,
                        "revision": run["revision"],
                        "token": run["token"],
                    },
                )
            next_job = call("sam", "POST", "/jobs", payload)
            require(
                next_job["status"] == "held"
                and next_job["context"]["intent"]["field"] == "correction",
                "must ask first",
            )
            child = call(
                "sam", "POST", f"/jobs/{next_job['id']}/clarify", {"answer": "确认办理"}
            )
            require(
                not child["attempts"]
                and (
                    child["status"] == "held"
                    or (
                        child["status"] == "pending"
                        and [k for k, _ in child["steps"]] == [tool]
                    )
                ),
                "unexpected plan",
            )
            require(child["text"] == run["candidate"], "candidate mismatch")
            record.update(
                candidate=child["text"],
                status=child["status"],
                checks=run["checked"],
                model=(child["context"].get("selection") or {}).get("model"),
                reason=child["context"]["reason"],
            )
    return records


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
