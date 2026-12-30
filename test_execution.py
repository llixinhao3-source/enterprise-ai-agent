import json
import os
import sqlite3
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from fastapi.testclient import TestClient

import handoff
import service
import workflows
from api import app


class Execution(unittest.TestCase):
    def setUp(self):
        self.db = self.enterContext(tempfile.TemporaryDirectory()) + "/tasks.db"
        self.enterContext(
            patch.dict(
                os.environ,
                TASK_DB=self.db,
                AGENT_RAG="tags",
                LOCAL_MODEL="",
                EXECUTION_DEVICES=json.dumps({"desk-a": "a" * 24}),
            )
        )
        for k in list(os.environ):
            if k.startswith("WORKFLOW_"):
                os.environ.pop(k)
        self.c = self.enterContext(TestClient(app))
        self.claim = {
            "protocol": "execution/1",
            "device": "desk-a",
            "revision": 1,
            "action": "claim",
        }

    def post(self, path, body, code=200, who=""):
        headers = {"X-Device-Key": "a" * 24}
        if who:
            headers["Authorization"] = "Bearer " + who
        r = self.c.post(path, json=body, headers=headers)
        self.assertEqual(r.status_code, code, r.text)
        return r.json()

    def start(self, target="server"):
        self.post("/jobs", {"scenario": "support", "text": "电脑故障"}, 201)
        return self.assign(target)

    def assign(self, target, expected=0, code=200, who=""):
        return self.post(
            "/jobs/1/handoff",
            {
                "protocol": "execution/1",
                "target": target,
                "expected": expected,
                "device": "desk-a" if target == "desktop" else "",
            },
            code,
            who,
        )

    def decision(self, p, code=200, approved=True, who=""):
        return self.post(
            "/jobs/1/decision",
            {
                "approved": approved,
                "execution_revision": p["revision"],
                "checkpoint": p["checkpoint"],
            },
            code,
            who,
        )

    def worker(self, body=None, code=200):
        return self.post("/jobs/1/worker", body or self.claim, code)

    def result(self, c):
        return dict(
            self.claim,
            action="complete",
            lease=c["lease"],
            fence=c["fence"],
            manifest=handoff.manifest(c["steps"]),
        )

    def test_server(self):
        p = self.start()
        self.assertEqual(p, self.assign("server"))
        self.post("/jobs/1/decision", {"approved": True}, 409)
        self.decision(dict(p, checkpoint="old"), 409)
        self.assertEqual(self.decision(p)["status"], "done")
        self.decision(p, 409)

    def test_frozen(self):
        p = self.start()
        with sqlite3.connect(self.db) as db:
            db.execute("update jobs set body='changed'")
        self.decision(p, 409)

    def test_rollback(self):
        p = self.start()
        execute = workflows.execute

        def crash(*args):
            execute(*args)
            raise RuntimeError("interrupt before commit")

        with (
            patch.object(workflows, "execute", crash),
            self.assertRaisesRegex(RuntimeError, "interrupt before commit"),
        ):
            self.decision(p)
        with sqlite3.connect(self.db) as db:
            for table in ("tickets", "attempts", "tool_trace"):
                self.assertEqual(
                    db.execute("select count(*) from " + table).fetchone()[0], 0
                )
        self.assertEqual(self.c.get("/jobs/1").json()["execution"], p)
        self.assertEqual(self.decision(p)["status"], "done")

    def test_retry(self):
        p = self.start()
        with patch.dict(service.TOOLS, ticket=("demo", lambda db, text: 1 / 0)):
            failed = self.decision(p)["execution"]
        self.assertEqual(failed["phase"], "retry")
        self.post(
            "/jobs/1/retry",
            {"execution_revision": 1, "checkpoint": p["checkpoint"]},
            409,
        )
        success = self.post(
            "/jobs/1/retry",
            {"execution_revision": 1, "checkpoint": failed["checkpoint"]},
        )
        self.assertEqual([x["ok"] for x in success["attempts"]], [False, True])

    def test_compete_and_expire(self):
        p = self.start("desktop")
        self.decision(p, 409)
        with ThreadPoolExecutor(2) as pool:
            rs = list(
                pool.map(
                    lambda _: self.c.post(
                        "/jobs/1/worker",
                        json=self.claim,
                        headers={"X-Device-Key": "a" * 24},
                    ),
                    range(2),
                )
            )
        self.assertEqual(sorted(r.status_code for r in rs), [200, 409])
        c = next(r.json() for r in rs if r.status_code == 200)
        self.assign("server", 1, 409)
        with patch.object(handoff, "time") as clock:
            clock.time.return_value = c["expires"] + 1
            self.worker(self.result(c), 409)
            c2 = self.worker()
            self.assertEqual(c2["fence"], 2)
            self.worker(self.result(c), 409)
            clock.time.return_value = c2["expires"] + 1
            new = self.assign("server", 1)
        self.worker(self.result(c2), 409)
        self.decision(p, 409)
        self.assertEqual(new["revision"], 2)
        self.assertEqual(self.decision(new)["status"], "done")

    def test_replay(self):
        p = self.start("desktop")
        with patch.dict(os.environ, EXECUTION_DEVICES="{}"):
            self.worker(code=409)
        c = self.worker()
        self.assertNotIn("电脑故障", str(c))
        result = self.result(c)
        bad = dict(result, manifest={"actions": ["note"], "units": 1})
        self.worker(bad, 409)
        ready = self.worker(result)
        self.assertEqual(ready, self.worker(result))
        self.worker(bad, 409)
        self.decision(p, 409)
        self.assertEqual(self.decision(ready)["status"], "done")
        self.assertEqual(self.worker(result)["phase"], "done")

    def test_reject(self):
        p = self.start("desktop")
        c = self.worker()
        self.assertEqual(self.decision(p, approved=False)["status"], "rejected")
        self.worker(self.result(c), 409)

    def test_two_reviewers(self):
        os.environ["WORKFLOW_MEMBERS"] = json.dumps(
            {
                "org.ops": {
                    "alice": {"submitter": "a-sub", "reviewer": "a-rev"},
                    "bob": {"submitter": "b-sub", "reviewer": "b-rev"},
                    "cai": {"reviewer": "c-rev"},
                }
            }
        )
        self.post(
            "/jobs",
            {"scenario": "logistics", "text": "运单 100 外箱破损"},
            201,
            "a-sub",
        )
        self.assign("server", 0, 409, "b-sub")
        p = self.assign("server", who="a-sub")
        self.decision(p, 409, who="a-rev")
        self.assertEqual(self.decision(p, who="b-rev")["attempts"], [])
        self.decision(p, 409, who="b-rev")
        self.assertEqual(self.decision(p, who="c-rev")["status"], "done")

    def test_gateway_changes_while_paused(self):
        p = self.start()
        for revision, scope in enumerate(["logistics", "support"]):
            response = self.c.put(
                "/tools/ticket/policy",
                json={"expected": revision, "allowed": [scope], "daily_limit": 1},
            )
            self.assertEqual(response.status_code, 200, response.text)
            if not revision:
                self.decision(p, 409)
                job = self.c.get("/jobs/1").json()
                self.assertEqual(job["execution"], p)
                self.assertEqual(job["approval"]["approved"], 0)
                self.assertEqual(
                    self.c.get("/jobs/1/trace").json()["trail"][-1]["action"],
                    "tool_denied",
                )
        self.assertEqual(self.decision(p)["status"], "done")

    def test_attempt_limit(self):
        p = self.start()
        with patch.dict(service.TOOLS, ticket=("demo", lambda db, text: 1 / 0)):
            job = self.decision(p)
            for _ in range(workflows.LIMIT - 1):
                job = self.post(
                    "/jobs/1/retry",
                    {
                        "execution_revision": 1,
                        "checkpoint": job["execution"]["checkpoint"],
                    },
                )
            self.assertEqual(job["execution"]["phase"], "failed")
            self.post(
                "/jobs/1/retry",
                {"execution_revision": 1, "checkpoint": job["execution"]["checkpoint"]},
                409,
            )
            self.assertEqual(
                len(self.c.get("/jobs/1").json()["attempts"]), workflows.LIMIT
            )
