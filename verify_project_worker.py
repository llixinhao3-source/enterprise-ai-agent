"""Run only against fresh disposable PostgreSQL and Redis instances."""

import os, sys, subprocess, json
from pathlib import Path
from fastapi import FastAPI
from fastapi.testclient import TestClient
from verify_reliability import isolated, SPACES
import preview_project as p
import redis, psycopg


def check():
    assert os.environ.get("PREVIEW_TEST_DATABASE") == "disposable"
    with psycopg.connect(os.environ["PREVIEW_PG"]) as db:
        assert not db.execute(
            "SELECT 1 FROM pg_namespace WHERE nspname LIKE 'preview_%'"
        ).fetchone()
    client = redis.Redis.from_url(os.environ["PREVIEW_REDIS"])
    assert client.dbsize() == 0
    os.environ["PREVIEW_PROJECTS"] = str(Path("business/projects").resolve())
    with isolated() as members:
        app = FastAPI()
        app.include_router(p.router)

        def call(project, user, path, data=None, dept=0):
            headers = {
                "X-Project": project,
                "Authorization": "Bearer "
                + next(iter(members[SPACES[dept]][user].values())),
            }
            with TestClient(app, headers=headers) as c:
                res = c.request(
                    "POST" if data is not None else "GET",
                    "/projects/" + path,
                    json=data,
                )
                assert res.status_code == 200, (res.status_code, res.text[:240])
                return res.json()

        jobs = []
        for project, dept in [("clock-store", 0), ("clock-guide", 1)]:
            text = call(project, "sam", "options/current/brief", dept=dept)["brief"]
            job = call(project, "sam", "plan", dict(text=text, token="sample-v7"), dept)
            key = job["id"]
            assert call(project, "sam", key + "/queue", {}, dept)["status"] == "review"
            cfg = call(project, "lead", "catalog/info", dept=dept)
            draft = call(
                project,
                "lead",
                "catalog/versions/test",
                dict(
                    name="质检助手",
                    profiles=cfg["profiles"],
                    sources=cfg["sources"],
                    tools=cfg["tools"],
                    expected=cfg["expected"],
                ),
                dept,
            )
            published = call(
                project, "lead", "catalog/versions/publish/" + draft["id"], {}, dept
            )
            assert call(project, "amy", "reviews/open", dept=dept)[0]["id"] == key
            call(
                project,
                "amy",
                "reviews/" + key + "/vote",
                dict(approved=True, note="reviewed"),
                dept,
            )
            call(
                project,
                "lead",
                "catalog/versions/restore",
                dict(target=0, expected=published["expected"]),
                dept,
            )
            assert call(project, "lead", "catalog/versions", dept=dept)["revision"] == 2
            current = call(project, "lead", "config/current", dept=dept)
            current.pop("revision")
            current["templates"]["clock"]["title"] = "简明指引"
            trial = call(project, "lead", "config/test", current, dept)
            updated = call(project, "lead", "config/publish/" + trial["id"], {}, dept)
            assert updated["revision"] == 1
            jobs.append((project, dept, key))
        assert client.llen("preview:v7:ready") == 2
        # Restart before pickup. Consume one wake-up and deliberately lose the other.
        assert p.project_store.signal(wait=True)
        client.delete("preview:v7:ready")
        proc = subprocess.Popen([sys.executable, "preview_project.py"])
        try:
            import time

            for project, dept, key in jobs:
                for _ in range(100):
                    task = call(project, "sam", key, dept=dept)
                    if task["status"] == "done":
                        break
                    time.sleep(0.5)
                assert task["status"] == "done", task["status"]
                assert task["receipt"]["attempt"] == 1
                trace = call(project, "lead", "catalog/traces/" + key, dept=dept)
                assert trace["evidence"]["verified"] == 3 and trace["shot_review"]["ok"]
                assert trace["structure"]["flagged"] == 0
                assert trace["edition"] == 0 and trace["state"] == "done"
                assert trace["receipt"]["sha256"] == task["receipt"]["sha256"]
                assert task["decision"]["reviewer"] == "amy"
                from unittest.mock import patch

                with patch.dict(os.environ, PREVIEW_NLI="", PREVIEW_CLIP=""):
                    result = call(
                        project,
                        "sam",
                        key + "/model-review",
                        dict(line=1, claim="核对原文"),
                        dept,
                    )
                    assert result["state"] == "disabled"
                assert call(project, "lead", "catalog/model-reviews", dept=dept)[
                    "states"
                ] == {"disabled": 1}
                call(
                    project,
                    "sam",
                    key + "/feedback",
                    dict(category="video", note="核对转场"),
                    dept,
                )
                (issue,) = call(project, "lead", "catalog/feedback", dept=dept)
                assert issue["job"] == key
                call(
                    project,
                    "lead",
                    "catalog/feedback/" + key,
                    dict(action="已核对"),
                    dept,
                )
                assert (
                    call(project, "sam", key, dept=dept)["feedback"]["resolution"]
                    == "已核对"
                )
                if os.getenv("PREVIEW_COMFY_TEST") == "1":
                    assert call(project, "sam", key + "/draft/color", {}, dept)["ready"]
                change = dict(document="manual", expected=0, action="withdraw")
                impact = call(
                    project, "lead", "catalog/knowledge/preview", change, dept
                )
                assert key in impact["tasks"]
                call(
                    project,
                    "lead",
                    "catalog/knowledge/apply",
                    dict(change, confirmation=impact["confirmation"]),
                    dept,
                )
                assert (
                    call(project, "lead", "catalog/knowledge", dept=dept)[0]["state"]
                    == "withdrawn"
                )
                overview = call(project, "lead", "catalog/trial", dept=dept)
                assert overview["done"] == 1 and overview["rework"] == 1
                params = dict(before=60, after=15, wage=100, redo=6, equipment=5)
                value = call(project, "lead", "catalog/estimate", params, dept)
                assert value["net"] == "60.00"
                print(project, task["receipt"]["seconds"], task["status"])
        finally:
            proc.terminate()
            proc.wait(timeout=10)
        assert not p.once()


if __name__ == "__main__":
    check()
