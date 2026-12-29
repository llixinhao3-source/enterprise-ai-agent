"""A new department reuses the note tool without changing the engine."""

import os
import tempfile
import unittest
from unittest.mock import patch

import service


class ScenarioReuse(unittest.TestCase):
    def test_training(self):
        training = dict(
            title="培训记录",
            goal="归档培训内容",
            example="培训结束，课程资料已归档",
            required=["课程", "培训"],
            tool="note",
        )
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.dict(
                os.environ, TASK_DB=os.path.join(tmp, "tasks.db"), LOCAL_MODEL=""
            ),
            patch.dict(service.SCENARIOS, training=training),
        ):
            held = service.propose("training", "资料已归档")
            self.assertEqual(service.inspect_job(held)["status"], "held")
            with self.assertRaises(ValueError):
                service.review(held, True)
            job = service.propose("training", training["example"])
            self.assertEqual(service.inspect_job(job)["status"], "pending")
            with service.database() as db:
                self.assertEqual(
                    db.execute("SELECT count(*) FROM notes").fetchone()[0], 0
                )
            self.assertEqual(service.review(job, True)["status"], "done")
            with service.database() as db:
                rows = db.execute("SELECT body FROM notes").fetchall()
                self.assertEqual(rows, [(training["example"],)])

    def test_catalog(self):
        from business.registry import catalog, tool
        from api import app
        from fastapi.testclient import TestClient

        with TestClient(app) as client:
            tools = client.get("/tools").json()
            self.assertEqual(tools["shipment"]["scenarios"], ["运输异常"])
            self.assertEqual(client.post("/tools").status_code, 405)
        with self.assertRaises(ValueError):
            tool("note", "duplicate")(lambda db, text: None)
        with self.assertRaises(ValueError):
            catalog({"bad": {"tool": "missing"}})

    def test_logistics(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.dict(os.environ, TASK_DB=os.path.join(tmp, "db"), LOCAL_MODEL=""),
        ):
            self.assertEqual(
                service.inspect_job(service.propose("logistics", "快递到了"))["status"],
                "held",
            )
            job = service.propose("logistics", "外箱破损")
            with service.database() as db:
                self.assertEqual(db.execute("SELECT * FROM shipments").fetchall(), [])
            service.review(job, True)
            with self.assertRaises(ValueError):
                service.review(job, True)
            with service.database() as db:
                self.assertEqual(
                    db.execute("SELECT * FROM shipments").fetchall(), [("外箱破损",)]
                )
