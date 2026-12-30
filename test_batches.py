"""Ordered checkpoints, competing consumers and cooperative stops."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import batches
import jobqueue as q
import service
from api import app


class BatchTest(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        dsn = ""
        if os.getenv("TEST_TEMP_POSTGRES") == "1":
            import pgserver

            server = pgserver.get_server(Path(tmp) / "pg")
            self.addCleanup(server.cleanup)
            dsn = server.get_uri()
        self.enterContext(
            patch.dict(
                os.environ,
                TASK_DB=tmp + "/local.db",
                QUEUE_DSN=dsn,
                AGENT_RAG="tags",
                LOCAL_MODEL="",
                WORKFLOW_SPACES='{"a.it":{"submitter":"sa","reviewer":"ra","admin":"aa"},"b.it":{"submitter":"sb","reviewer":"rb","admin":"ab"}}',
            )
        )
        self.c = self.enterContext(TestClient(app))
        self.body = {
            "items": [
                {"scenario": "training", "text": "培训归档"},
                {"scenario": "support", "text": "电脑故障"},
            ]
        }
        self.path = "/batches/" + self.call("/batches", self.body, code=202)["id"]

    def call(self, path, body=None, actor="sa", code=200):
        r = self.c.request(
            "GET" if body is None else "POST",
            path,
            json=body,
            headers={"Authorization": "Bearer " + actor, "Idempotency-Key": "run"},
        )
        self.assertEqual(r.status_code, code, r.text)
        return r.json()

    def test_scope_and_key(self):
        self.assertEqual(
            self.call("/batches", self.body, code=202)["id"], self.call(self.path)["id"]
        )
        self.call("/batches", {"items": self.body["items"][::-1]}, code=409)
        self.call("/batches", {"items": []}, code=422)
        self.call("/batches", {"items": self.body["items"] * 51}, code=422)
        self.call(self.path, actor="sb", code=409)
        self.assertEqual(self.call("/batches", actor="sb"), [])
        self.call(self.path + "/cancel", {}, actor="sb", code=409)
        self.call(self.path + "/pause", {}, actor="ra", code=403)

    def test_pause_during_item(self):
        real = service.propose

        def interrupt(**args):
            self.assertEqual(self.call(self.path + "/pause", {})["state"], "pausing")
            self.assertFalse(q.batch_once())
            return real(**args)

        with patch.object(service, "propose", side_effect=interrupt):
            q.batch_once()
        self.assertFalse(q.batch_once())
        state = self.call(self.path)
        self.assertEqual((state["state"], state["jobs"]), ("paused", [1]))
        self.call(self.path + "/resume", {})
        q.batch_once()
        state = self.call(self.path)
        self.assertEqual((state["state"], state["jobs"]), ("completed", [1, 2]))
        self.call(self.path + "/resume", {}, code=409)
        self.assertEqual(self.call("/jobs/2")["status"], "pending")

    def test_cancel_preserves_receipt(self):
        with q.transaction() as sql:
            key, _, item = batches.claim(sql)
        self.assertEqual(self.call(self.path + "/cancel", {})["state"], "cancelling")
        self.assertEqual(q.process(item)[1], 1)
        with q.transaction() as sql:
            sql("UPDATE batches SET due=0 WHERE id=?", (key,))
        with patch.object(service, "propose") as propose:
            q.batch_once()
            propose.assert_not_called()
        state = self.call(self.path)
        self.assertEqual((state["state"], state["jobs"]), ("cancelled", [1]))
        self.assertFalse(q.batch_once())
        self.call(self.path + "/resume", {}, code=409)

    def test_stale_lease_cannot_overwrite(self):
        with q.transaction() as sql:
            key, gen, _ = batches.claim(sql)
            sql("UPDATE batches SET due=0 WHERE id=?", (key,))
        q.batch_once()
        with q.transaction() as sql:
            batches.finish(sql, key, gen, "ready", 999, None)
        self.assertEqual(self.call(self.path)["jobs"], [1])
        self.call(self.path + "/cancel", {})
        self.assertFalse(q.batch_once())

    def test_budget_recovery(self):
        q.batch_once()
        with patch.object(service, "propose", side_effect=q.budget.BudgetExceeded()):
            q.batch_once()
        self.assertEqual(self.call(self.path)["state"], "budget_blocked")
        self.assertFalse(q.batch_once())
        self.call(self.path + "/resume", {})
        q.batch_once()
        self.assertEqual(self.call(self.path)["jobs"], [1, 2])

    def test_preflight_and_failed_item_resume(self):
        for invalid in ({"thread": "not valid"}, {"revision": 100}):
            items = [self.body["items"][0], self.body["items"][1] | invalid]
            response = self.c.post(
                "/batches",
                json={"items": items},
                headers={
                    "Authorization": "Bearer sa",
                    "Idempotency-Key": "bad-request",
                },
            )
            self.assertEqual(response.status_code, 409)
        self.assertEqual(len(self.call("/batches")), 1)
        q.batch_once()
        with patch.object(service, "propose", side_effect=ValueError("unavailable")):
            q.batch_once()
        self.assertEqual(self.call(self.path)["state"], "failed")
        self.call(self.path + "/resume", {})
        q.batch_once()
        self.assertEqual(self.call(self.path)["jobs"], [1, 2])
