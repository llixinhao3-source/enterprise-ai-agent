import os
import tempfile
import unittest
from unittest.mock import patch
from concurrent.futures import ThreadPoolExecutor
from fastapi.testclient import TestClient
from api import app
from service import database, TOOLS


class Workflow(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = patch.dict(
            os.environ,
            TASK_DB=tmp.name + "/db",
            LOCAL_MODEL="",
            WORKFLOW_SUBMITTER="one",
            WORKFLOW_REVIEWER="two",
            WORKFLOW_ADMIN="three",
        )
        env.start()
        self.addCleanup(env.stop)
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.data = dict(
            scenario="logistics", text="外箱破损", extra=["ticket", "note"]
        )

    def call(self, path, key="one", body=None, code=200, method="post"):
        r = self.client.request(
            method, path, json=body, headers={"Authorization": "Bearer " + key}
        )
        self.assertEqual(r.status_code, code, r.text)
        return r.json()

    def start(self):
        return self.call("/jobs", body=self.data, code=201)

    def approve(self, code=200):
        return self.call("/jobs/1/decision", "two", dict(approved=True), code)

    def counts(self):
        with database() as db:
            return [
                db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
                for table in ("shipments", "tickets", "notes")
            ]

    def test_atomic_recovery(self):
        self.start()

        def crash(db, text):
            db.execute("INSERT INTO tickets VALUES(?)", (text,))
            raise RuntimeError("simulated")

        with patch.dict(TOOLS, ticket=("test", crash)):
            failed = self.approve()
        self.assertEqual(failed["status"], "failed")
        self.assertEqual(self.counts(), [0, 0, 0])
        self.assertEqual(failed["attempts"][0]["units"], 5)
        self.approve(409)
        self.call("/jobs/1/retry", "one", code=403)
        self.assertEqual(self.call("/jobs/1/retry", "two")["status"], "done")
        self.call("/jobs/1/retry", "two", code=409)
        self.assertEqual(self.counts(), [1, 1, 1])
        m = self.call("/overview", method="get")["metrics"]
        self.assertEqual((m["attempts"], m["rate"], m["units"]), (2, 50, 11))

    def test_limit(self):
        self.start()
        with patch.dict(TOOLS, note=("test", lambda db, text: 1 / 0)):
            self.approve()
            for n in (2, 3):
                self.assertEqual(len(self.call("/jobs/1/retry", "two")["attempts"]), n)
            self.call("/jobs/1/retry", "two", code=409)
        self.assertEqual(self.counts(), [0, 0, 0])

    def test_permissions(self):
        self.assertEqual(self.client.get("/overview").status_code, 401)
        self.call("/jobs", "two", self.data, 403)
        self.start()
        for key in ("one", "three"):
            self.call("/jobs/1/decision", key, dict(approved=True), 403)
            self.call("/tools/ticket", "two", dict(enabled=False), 403, "put")
        self.call("/tools/ticket", "three", dict(enabled=False), method="put")
        self.approve(409)
        self.call("/jobs", body=self.data, code=409)
        self.call("/tools/ticket", "three", dict(enabled=True), method="put")
        self.assertEqual(self.approve()["status"], "done")

    def test_invalid(self):
        for extra in [["report"], ["note", "note"], ["shipment"], ["unknown"]]:
            self.call("/jobs", body=dict(self.data, extra=extra), code=409)
        with patch.dict(os.environ, WORKFLOW_ADMIN=""):
            self.call("/overview", method="get", code=503)

    def test_parallel(self):
        self.start()

        def decide(_):
            return self.client.post(
                "/jobs/1/decision",
                headers={"Authorization": "Bearer two"},
                json={"approved": True},
            ).status_code

        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(sorted(pool.map(decide, range(2))), [200, 409])
        self.assertEqual(self.counts(), [1, 1, 1])

    def test_training(self):
        job = self.call(
            "/jobs",
            body=dict(scenario="training", text="课程结束", extra=["report"]),
            code=201,
        )
        self.assertEqual(job["steps"], [["note", 1], ["report", 1]])
        self.assertIn('"notes": 1', self.approve()["result"])
