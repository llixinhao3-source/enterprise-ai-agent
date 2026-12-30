"""Synthetic client retries, process failures and approval boundaries."""

import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import jobqueue as q
import service
from api import app


class Delivery(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        dsn = ""
        if os.getenv("TEST_TEMP_POSTGRES") == "1":
            import pgserver

            server = pgserver.get_server(Path(tmp.name) / "pg")
            self.addCleanup(server.cleanup)
            dsn = server.get_uri()
        self.enterContext(
            patch.dict(
                os.environ,
                TASK_DB=tmp.name + "/jobs.db",
                QUEUE_DSN=dsn,
                LOCAL_MODEL="",
                AGENT_RAG="tags",
                WORKFLOW_SPACES='{"a.it":{"submitter":"sa","reviewer":"ra","admin":"aa"},'
                '"b.it":{"submitter":"sb","reviewer":"rb","admin":"ab"}}',
            )
        )
        self.client = self.enterContext(TestClient(app))
        self.data = {"scenario": "support", "text": "电脑故障"}
        q.init()

    def send(self, key="case-1", actor="sa", **changes):
        headers = {"Authorization": "Bearer " + actor}
        if key is not None:
            headers["Idempotency-Key"] = key
        return self.client.post("/queue", json=self.data | changes, headers=headers)

    def test_replay_scope_and_roles(self):
        first = self.send().json()
        self.assertEqual(self.send(extra=[]).json(), first)
        self.assertEqual(self.send(actor="ra").status_code, 403)
        self.assertEqual(self.send(text="其他请求").status_code, 409)
        self.assertEqual(self.send(revision=2).status_code, 409)
        self.assertNotEqual(self.send(actor="sb").json()["id"], first["id"])
        self.assertNotEqual(self.send(None).json(), self.send(None).json())
        for bad in ("", "a b", "a" * 129):
            self.assertEqual(self.send(bad).status_code, 422)

    def test_concurrent_replay(self):
        with ThreadPoolExecutor(6) as pool:
            results = list(pool.map(lambda _: self.send(), range(24)))
        self.assertTrue(all(r.status_code == 202 for r in results))
        self.assertEqual(len({r.json()["id"] for r in results}), 1)
        self.assertTrue(q.once())
        self.assertFalse(q.once())
        self.assertEqual(self.send().json(), dict(results[0].json(), state="ready"))
        out = self.client.get("/overview", headers={"Authorization": "Bearer sa"})
        self.assertEqual(out.json()["recent"], [[1, "pending"]])

    def test_retry_and_recover(self):
        key = q.enqueue(self.data, "same")["id"]
        with patch.object(q, "time") as clock:
            clock.time.return_value = 100
            with patch.object(service, "_dispatch", side_effect=OSError()):
                self.assertTrue(q.once())
            self.assertEqual(q.status(key)["retry_at"], 102)
            self.assertFalse(q.once())
            clock.time.return_value = 102
            self.assertTrue(q.once())
        self.assertEqual(
            q.status(key), {"id": key, "tries": 2, "state": "ready", "job": 1}
        )
        with service.database() as db:
            self.assertEqual(
                db.execute("SELECT count(*) FROM tickets").fetchone()[0], 0
            )

    def test_exhaustion_and_invalid_input(self):
        key = q.enqueue(self.data, "same")["id"]
        with (
            patch.object(q, "time") as clock,
            patch.object(service, "_dispatch", side_effect=OSError()),
        ):
            for now in [100, 102, 110]:
                clock.time.return_value = now
                self.assertTrue(q.once())
                self.assertFalse(q.once())
        self.assertEqual(q.status(key)["tries"], 3)
        self.assertEqual(q.enqueue(self.data, "same"), {"id": key, "state": "failed"})
        bad = q.enqueue(dict(self.data, text=""))["id"]
        q.once()
        self.assertEqual(
            q.status(bad), {"id": bad, "tries": 1, "state": "failed", "job": None}
        )

    def test_conflicting_submissions(self):
        def submit(i):
            return self.send(text=f"电脑故障 {i % 2}").status_code

        with ThreadPoolExecutor(6) as pool:
            codes = list(pool.map(submit, range(24)))
        self.assertEqual(sorted(codes), [202] * 12 + [409] * 12)
        with q.transaction() as sql:
            self.assertEqual(
                sql("SELECT count(*) FROM proposal_queue").fetchone()[0], 1
            )

    def test_commit_before_worker_crash(self):
        key = q.enqueue(self.data, "case")["id"]
        self.assertEqual(q.claim()[0], key)
        job = service.propose(**self.data, request_id=key)
        # Simulate a crash after persisting the receipt, before acknowledging.
        with q.transaction() as sql:
            sql("UPDATE proposal_queue SET lease=0 WHERE id=?", (key,))
        with patch.object(service, "propose") as propose:
            self.assertTrue(q.once())
            propose.assert_not_called()
        self.assertEqual(
            q.status(key), {"id": key, "state": "ready", "tries": 2, "job": job}
        )
        self.assertEqual(q.enqueue(self.data, "case"), {"id": key, "state": "ready"})
        with service.database() as db:
            self.assertEqual(db.execute("SELECT count(*) FROM jobs").fetchone()[0], 1)
            self.assertEqual(
                db.execute("SELECT count(*) FROM tickets").fetchone()[0], 0
            )

    def test_unexpected_failure_keeps_worker_available(self):
        key = q.enqueue(self.data)["id"]
        with (
            patch.object(service, "propose", side_effect=RuntimeError("private text")),
            self.assertLogs("jobqueue", "ERROR") as logs,
        ):
            self.assertTrue(q.once())
        other = q.enqueue(self.data)["id"]
        self.assertNotIn("private text", str(logs.output))
        self.assertIn("retry_at", q.status(key))
        self.assertTrue(q.once())
        self.assertEqual(q.status(other)["state"], "ready")
