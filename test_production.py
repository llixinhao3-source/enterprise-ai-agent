import base64
import hashlib
import json
import os
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import production_worker
import service
from api import app


class ProductionTests(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(
            patch.dict(
                os.environ,
                TASK_DB=tmp + "/db",
                LOCAL_MODEL="",
                AGENT_RAG="tags",
                PRODUCTION_GOALS="clip,color",
            )
        )
        for k in list(os.environ):
            if k.startswith("WORKFLOW_"):
                del os.environ[k]
        self.client = self.enterContext(TestClient(app))
        self.base = "/jobs/1/production"
        self.raw = base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+X2ZkAAAAASUVORK5CYII="
        )
        self.body = {"text": base64.b64encode(self.raw).decode()}
        self.plan = {
            "goal": "clip",
            "caption": "培训通知",
            "digest": hashlib.sha256(self.raw).hexdigest(),
            "size": len(self.raw),
        }
        self.yes = {"approved": True}

    def call(self, path, body=None, status=200, key="alice", method=None):
        r = self.client.request(
            method or ("POST" if body else "GET"),
            path,
            json=body,
            headers={"Authorization": "Bearer " + key},
        )
        self.assertEqual(r.status_code, status, r.text[:180])
        return r.json()

    def ready(self):
        self.call("/jobs", {"scenario": "training", "text": "培训完成请归档"}, 201)
        self.call("/jobs/1/decision", self.yes, key="bob")
        self.path = self.base + "/" + self.call(self.base, self.plan)["id"]

    def submit(self):
        self.ready()
        self.call(self.path + "/decision", self.yes, key="bob")
        self.call(self.path + "/submit", self.body)

    def test_scope(self):
        os.environ["WORKFLOW_MEMBERS"] = json.dumps(
            {
                "org.ops": {
                    "a": {"submitter": "alice", "reviewer": "mine"},
                    "b": {"reviewer": "bob", "submitter": "other"},
                },
                "org.hr": {"a": {"submitter": "hr"}},
            }
        )
        self.ready()
        self.call(self.path + "/decision", self.yes, 409, "mine")
        self.call(self.base, status=409, key="hr")
        self.call(self.base, status=409, key="other")
        self.call(self.path + "/decision", self.yes, key="bob")
        self.call(self.path + "/submit", self.body, 409, "other")
        self.call("/production/summary", status=403)

    def test_approval(self):
        self.ready()
        self.call(self.base, self.plan, 409)
        self.call(self.base, {**self.plan, "goal": "restore"}, 409)
        self.call(self.path + "/submit", self.body, 409)
        self.call(self.path + "/decision", self.yes)
        self.call(
            self.path + "/submit",
            {"text": base64.b64encode(self.raw + b"!").decode()},
            409,
        )
        self.call(self.path + "/submit", self.body)
        self.call(self.path + "/submit", self.body, 409)

    def test_revoke(self):
        self.submit()
        os.environ["PRODUCTION_GOALS"] = ""
        with service.database() as db:
            self.assertFalse(production_worker.once(db))
            self.assertEqual(
                db.execute("SELECT state,source FROM productions").fetchone(),
                ("failed", None),
            )

    def test_retry(self):
        self.submit()
        with (
            service.database() as db,
            patch("production_worker.render", side_effect=[OSError(), b"result"]),
        ):
            self.assertTrue(production_worker.once(db))
            self.assertFalse(production_worker.once(db))
            with db:
                db.execute("UPDATE productions SET updated=0")
            self.assertTrue(production_worker.once(db))
            self.assertFalse(production_worker.once(db))
            self.assertIsNone(
                db.execute("SELECT source FROM productions").fetchone()[0]
            )
        self.assertEqual(self.client.get(self.path + "/output").content, b"result")
        self.call(self.path + "/feedback", {"adopted": False})
        self.call(self.path + "/feedback", {"adopted": True})
        self.call(self.path, method="DELETE")
        self.call(self.path + "/feedback", {"adopted": False}, 409)
        self.call(self.path + "/output", status=409)
        metrics = self.call("/production/summary")["media"][0]
        self.assertEqual((metrics["adopted"], metrics["rework"]), (1, 0))
        self.assertEqual(
            (
                metrics["completed"],
                metrics["available"],
                metrics["attempts"],
                metrics["unpriced"],
            ),
            (1, 0, 2, 1),
        )

    def test_uncertain(self):
        self.plan.update(goal="color", caption="")
        self.submit()
        with service.database() as db:

            def lost(*args):
                with db:
                    db.execute("UPDATE productions SET state='sending'")
                raise TimeoutError()

            with patch("production_worker.comfy", side_effect=lost):
                self.assertTrue(production_worker.once(db))
                self.assertFalse(production_worker.once(db))
            self.assertEqual(
                db.execute("SELECT state,source FROM productions").fetchone(),
                ("uncertain", None),
            )
