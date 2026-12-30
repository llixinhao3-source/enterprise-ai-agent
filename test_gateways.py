"""Gateway decisions, real DB transactions, simulated provider responses."""

import io
import json
import os
import subprocess
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock, patch
from urllib.error import HTTPError

from fastapi.testclient import TestClient

import jobqueue
import model_gateway as models
import service
from api import app
from verify_gateways import ROUTES


class Gateways(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(
            patch.dict(
                os.environ,
                TASK_DB=tmp + "/test.db",
                MODEL_ROUTES=json.dumps(ROUTES),
                MODEL_CONCURRENCY="1",
                LOCAL_MODEL="",
                AGENT_RAG="tags",
            )
        )
        self.c = self.enterContext(TestClient(app))
        self.data = {"scenario": "logistics", "text": "运输延误", "extra": ["ticket"]}

    def test_refusal(self):
        for status in (404, 429):
            reply = {
                "choices": [{"message": {"content": '{"decision":"hold"}'}}],
                "usage": {"prompt_tokens": 23, "completion_tokens": 4},
            }
            op = Mock(
                side_effect=[
                    HTTPError("", status, "", {}, None),
                    io.BytesIO(json.dumps(reply).encode()),
                ]
            )
            usage = []
            self.assertEqual(
                models.generate("backup", "synthetic", ["pass", "hold"], usage, op),
                "hold",
            )
            self.assertEqual(usage[0]["input"], 23)
            self.assertEqual(usage[0]["refused"][0]["status"], status)
            self.assertEqual(usage[0]["protocol"], "chat")
            self.assertEqual(op.call_count, 2)

    def test_no_uncertain_failover(self):
        for failure in [
            TimeoutError(),
            HTTPError("", 500, "", {}, None),
            io.BytesIO(b"{}"),
            io.BytesIO(
                json.dumps({"response": '{"decision":"pass"}', "done": False}).encode()
            ),
            io.BytesIO(json.dumps({"response": '{"decision":"unknown"}'}).encode()),
        ]:
            op = Mock(side_effect=[failure])
            with self.assertRaises(models.ModelError):
                models.generate("backup", "synthetic", ["pass", "hold"], [], op)
            self.assertEqual(op.call_count, 1)
        with (
            patch.dict(os.environ, MODEL_ROUTES='{"a":[]}'),
            self.assertRaises(models.ModelError),
        ):
            models.routes()

    def test_shared_capacity(self):
        with models.admission(service.database, "selector"):
            self.assertEqual(self.c.get("/gateways").json()["active"], 1)
            with (
                patch.object(service, "dispatch") as call,
                self.assertRaises(service.WorkerUnavailable),
            ):
                service.metered("selector", {})
            call.assert_not_called()
        self.assertEqual(self.c.get("/gateways").json()["active"], 0)
        with service.database() as db, db:
            db.execute("INSERT INTO model_slots VALUES('expired','selector',0)")
        with models.admission(service.database, "selector"):
            self.assertEqual(self.c.get("/gateways").json()["active"], 1)

    def config(self, revision=0, allowed=None, limit=1, code=200):
        r = self.c.put(
            "/tools/ticket/policy",
            json={"expected": revision, "allowed": allowed, "daily_limit": limit},
        )
        self.assertEqual(r.status_code, code, r.text)
        return r.json()

    def submit(self):
        r = self.c.post("/jobs", json=self.data)
        self.assertEqual(r.status_code, 201, r.text)
        return r.json()["id"]

    def approve(self, job):
        return self.c.post(f"/jobs/{job}/decision", json={"approved": True})

    def test_current_scope_and_receipt(self):
        j = self.submit()
        self.config(allowed=["support"])
        self.config(code=409)
        self.config(1, ["training"], code=409)
        self.assertEqual(self.approve(j).status_code, 409)
        self.assertEqual(self.c.get("/jobs/1").json()["approval"]["approved"], 0)
        self.assertEqual(
            self.c.get("/jobs/1/trace").json()["trail"][-1]["action"], "tool_denied"
        )
        self.config(1, ["logistics"])
        self.assertEqual(self.approve(j).json()["status"], "done")
        self.assertEqual(
            self.c.get("/jobs/1/trace").json()["receipts"][-1]["revision"], 2
        )
        self.assertEqual(self.approve(j).status_code, 409)

    def test_parallel_last_unit(self):
        jobs = [self.submit(), self.submit()]
        self.config()
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(
                sorted(r.status_code for r in pool.map(self.approve, jobs)), [200, 409]
            )
        with service.database() as db:
            for table in ("tickets", "shipments"):
                self.assertEqual(
                    db.execute(f"SELECT count(*) FROM {table}").fetchone()[0], 1
                )
        self.assertEqual(self.c.get("/gateways").json()["tools"]["ticket"]["used"], 1)
        with patch("tool_gateway.today", return_value="2099-01-01"):
            self.assertEqual(
                self.c.get("/gateways").json()["tools"]["ticket"]["used"], 0
            )

    def test_recheck_retry(self):
        self.config()
        j = self.submit()
        with patch.dict(service.TOOLS, ticket=("demo", lambda db, text: 1 / 0)):
            self.assertEqual(self.approve(j).json()["status"], "failed")
        self.assertEqual(self.c.get("/gateways").json()["tools"]["shipment"]["used"], 0)
        self.config(1, limit=0)
        self.assertEqual(self.c.post("/jobs/1/retry").status_code, 409)
        self.config(2)
        self.assertEqual(self.c.post("/jobs/1/retry").json()["status"], "done")
        self.assertEqual(self.c.get("/gateways").json()["tools"]["ticket"]["used"], 1)

    def test_role_and_department(self):
        spaces = {
            k + ".ops": {"submitter": k + "s", "reviewer": k + "r", "admin": k + "a"}
            for k in ("one", "two")
        }
        with patch.dict(os.environ, WORKFLOW_SPACES=json.dumps(spaces)):
            for token in ("ones", "oner"):
                self.c.headers["Authorization"] = "Bearer " + token
                self.assertEqual(self.c.get("/gateways").status_code, 403)
                self.config(code=403)
            self.c.headers["Authorization"] = "Bearer onea"
            self.config()
            self.c.headers["Authorization"] = "Bearer twoa"
            self.assertEqual(
                self.c.get("/gateways").json()["tools"]["ticket"]["revision"], 0
            )

    def test_uncertain_queue_result(self):
        with patch.dict(os.environ, QUEUE_DSN="", LOCAL_MODEL="native"):
            original = service._dispatch

            def fake(role, data):
                if role == "reviewer":
                    raise subprocess.TimeoutExpired("worker", 100)
                return original(role, data)

            jobqueue.init()
            key = jobqueue.enqueue(self.data)["id"]
            with patch.object(service, "_dispatch", side_effect=fake):
                self.assertTrue(jobqueue.once())
            self.assertEqual(jobqueue.status(key)["state"], "failed")
            self.assertEqual(jobqueue.status(key)["tries"], 1)
            self.assertFalse(jobqueue.once())
            self.assertEqual(self.c.get("/gateways").json()["active"], 0)

    def test_final_vote_after_policy_change(self):
        members = {
            "org.team": {
                "a": {"submitter": "a"},
                "b": {"reviewer": "b"},
                "c": {"reviewer": "c"},
                "d": {"admin": "d"},
            }
        }
        with patch.dict(os.environ, WORKFLOW_MEMBERS=json.dumps(members)):

            def login(name):
                self.c.headers["Authorization"] = "Bearer " + name

            login("a")
            key = self.submit()
            login("b")
            self.assertEqual(self.approve(key).json()["approval"]["approved"], 1)
            login("d")
            self.config(allowed=["support"])
            login("c")
            self.assertEqual(self.approve(key).status_code, 409)
            self.assertEqual(self.c.get("/jobs/1").json()["approval"]["approved"], 1)
            login("d")
            self.config(1, allowed=["logistics"])
            login("c")
            self.assertEqual(self.approve(key).json()["status"], "done")
