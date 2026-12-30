import json
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from fastapi.testclient import TestClient

import delivery_queue as queue
import service
import workspace
from api import app


class Delivery(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(
            patch.dict(
                os.environ, TASK_DB=tmp + "/db", LOCAL_MODEL="", AGENT_RAG="tags"
            )
        )
        for key in list(os.environ):
            if key.startswith("WORKFLOW_"):
                del os.environ[key]
        self.c = self.enterContext(TestClient(app))
        self.db = self.enterContext(service.database())

    def post(self, path, data, code=200, key=""):
        r = self.c.post(path, json=data, headers={"Authorization": "Bearer " + key})
        self.assertEqual(r.status_code, code, r.text)
        return r.json()

    def prepare(self, scenario="support", key=""):
        job = self.post(
            "/jobs", {"scenario": scenario, "text": "电脑故障，运输外箱破损"}, 201, key
        )
        path = "/jobs/" + str(job["id"])
        p = self.post(
            path + "/handoff",
            {"protocol": "execution/1", "expected": 0, "target": "server"},
            200,
            key,
        )
        return path, {"checkpoint": p["checkpoint"], "execution_revision": 1}

    def schedule(self, **opts):
        path, p = self.prepare()
        self.assertEqual(self.post(path + "/dispatch", p | opts)["status"], "queued")
        return path, p

    def test_priority(self):
        self.schedule()
        self.schedule(priority=2)
        self.schedule(priority=2)
        for job in [2, 3, 1]:
            ticket = queue.claim(self.db, "alpha")
            self.assertEqual(ticket[0], job)
            self.assertEqual(queue.execute(self.db, ticket), "done")
        metrics = self.c.get("/dispatch").json()
        self.assertEqual(metrics["worker_completed"], 3)
        self.assertEqual(metrics["attempt_units"], 6)

    def test_lease(self):
        path, p = self.schedule(preferred="alpha")
        self.assertIsNone(queue.claim(self.db, "beta"))
        t = queue.claim(self.db, "alpha")
        expiry = queue.info(self.db, 1)["expires"]
        with patch.object(queue, "time") as clock:
            clock.time.return_value = expiry - 1
            queue.beat(self.db, t)
            clock.time.return_value = expiry + 1
            self.assertIsNone(queue.claim(self.db, "beta"))
            clock.time.return_value = expiry + 20
            self.assertEqual(queue.summary(self.db)["expired"], 1)
            new = queue.claim(self.db, "beta")
            with self.assertRaises(queue.Stale):
                queue.beat(self.db, t)
            with self.assertRaises(queue.Stale):
                queue.execute(self.db, t)
            self.assertEqual(new, (1, "beta", 2))
        self.assertEqual(queue.execute(self.db, new), "done")
        with self.assertRaises(queue.Stale):
            queue.execute(self.db, new)
        self.post(path + "/dispatch", p, 409)

    def test_preference_fallback(self):
        self.schedule(preferred="offline")
        with patch.object(queue, "time") as clock:
            clock.time.return_value = (
                self.db.execute("select created from deliveries").fetchone()[0]
                + queue.PREFERENCE
            )
            self.assertEqual(queue.claim(self.db, "beta")[0], 1)

    def test_race(self):
        path, p = self.schedule()
        self.post(path + "/decision", p | {"approved": True}, 409)

        def claim(name):
            with service.database() as db:
                return queue.claim(db, name)

        with ThreadPoolExecutor(2) as pool:
            winners = [t for t in pool.map(claim, ["a", "b"]) if t]
        self.assertEqual(len(winners), 1)
        self.assertEqual(queue.execute(self.db, winners[0]), "done")

    def test_policy_change(self):
        path, p = self.schedule()
        for rev, scope in enumerate(["logistics", "support"]):
            self.assertEqual(
                self.c.put(
                    "/tools/ticket/policy",
                    json={"allowed": [scope], "daily_limit": 1, "expected": rev},
                ).status_code,
                200,
            )
            if not rev:
                self.assertEqual(
                    queue.execute(self.db, queue.claim(self.db, "a")), "blocked"
                )
                self.assertEqual(self.c.get(path).json()["attempts"], [])
        self.post(path + "/redispatch", p | {"generation": 2}, 409)
        self.post(path + "/redispatch", p | {"generation": 1})
        self.assertEqual(queue.execute(self.db, queue.claim(self.db, "b")), "done")

    def test_members(self):
        os.environ["WORKFLOW_MEMBERS"] = json.dumps(
            {
                "org.ops": {
                    "a": {"submitter": "submit", "reviewer": "own"},
                    "b": {"reviewer": "first"},
                    "c": {"reviewer": "second"},
                }
            }
        )
        path, p = self.prepare("logistics", "submit")
        self.post(path + "/dispatch", p, 403, "submit")
        self.post(path + "/dispatch", p, 409, "first")
        self.post(path + "/decision", p | {"approved": True}, 200, "first")
        for who in ["first", "own"]:
            self.post(path + "/dispatch", p, 409, who)
        self.post(path + "/dispatch", p, 200, "second")
        self.assertEqual(
            self.c.get(
                "/dispatch", headers={"Authorization": "Bearer submit"}
            ).status_code,
            403,
        )
        self.assertIsNone(queue.claim(self.db, "a"))
        token = workspace.scope.set("org.ops")
        try:
            with service.database() as db:
                self.assertEqual(queue.execute(db, queue.claim(db, "a")), "done")
        finally:
            workspace.scope.reset(token)

    def test_invalid(self):
        path, p = self.prepare()
        self.post(path + "/dispatch", p | {"priority": 3}, 422)
        self.post(path + "/dispatch", p | {"checkpoint": "old"}, 409)
        self.assertEqual(self.c.get(path).json()["approval"]["approved"], 0)

    def test_backup_device(self):
        os.environ["EXECUTION_DEVICES"] = json.dumps({"a": "a" * 20, "b": "b" * 20})
        self.post("/jobs", {"scenario": "support", "text": "电脑故障"}, 201)
        data = {
            "protocol": "execution/1",
            "target": "desktop",
            "device": "a",
            "backup": "b",
            "expected": 0,
        }
        self.post("/jobs/1/handoff", data | {"backup": "a"}, 409)
        p = self.post("/jobs/1/handoff", data)

        def worker(device, code=200, **fields):
            result = self.c.post(
                "/jobs/1/worker",
                headers={"X-Device-Key": device * 20},
                json={
                    "action": "claim",
                    "protocol": "execution/1",
                    "revision": 1,
                    "device": device,
                    **fields,
                },
            )
            self.assertEqual(result.status_code, code, result.text)
            return result.json()

        def complete(ticket):
            return {
                "action": "complete",
                "lease": ticket["lease"],
                "fence": ticket["fence"],
                "manifest": {"actions": ["ticket"], "units": 2},
            }

        worker("b", 409)
        with patch("handoff.time") as clock:
            clock.time.return_value = p["available"] - 1
            old = worker("a")
            clock.time.return_value = p["available"] + 1
            worker("b", 409)
            clock.time.return_value = old["expires"] + 1
            new = worker("b")
            worker("a", 409, **complete(old))
            self.assertEqual(self.post("/jobs/1/handoff", data)["device"], "b")
            self.assertEqual(worker("b", **complete(new))["phase"], "approval")
