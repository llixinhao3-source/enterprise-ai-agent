"""Named members, two-person approvals, owner propagation and audit boundaries."""

import json
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import governance
import jobqueue as q
import runtime
from api import app


class Governance(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        dsn = ""
        if os.getenv("TEST_TEMP_POSTGRES") == "1":
            import pgserver

            server = pgserver.get_server(Path(tmp) / "pg")
            self.addCleanup(server.cleanup)
            dsn = server.get_uri()
        self.db = tmp + "/local.db"
        members = {
            "org.ops": {
                "alice": {"submitter": "a-submit", "reviewer": "a-review"},
                "bob": {"submitter": "b-submit", "reviewer": "b-review"},
                "cai": {"reviewer": "c-review"},
                "dana": {"admin": "d-admin"},
            },
            "org.hr": {"hr": {"admin": "hr-admin"}},
        }
        self.enterContext(
            patch.dict(
                os.environ,
                WORKFLOW_MEMBERS=json.dumps(members),
                TASK_DB=self.db,
                AGENT_RAG="tags",
                LOCAL_MODEL="",
                QUEUE_DSN=dsn,
            )
        )
        self.c = self.enterContext(TestClient(app))
        self.data = {
            "scenario": "logistics",
            "text": "运单 100 外箱破损",
            "thread": "same",
        }
        self.yes = {"approved": True}

    def call(self, path, who="a-submit", body=None, code=200, method=None):
        r = self.c.request(
            method or ("POST" if body is not None else "GET"),
            path,
            json=body,
            headers={"Authorization": "Bearer " + who, "Idempotency-Key": "shared-id"},
        )
        self.assertEqual(r.status_code, code, r.text)
        return r.json()

    def submit(self):
        return self.call("/jobs", body=self.data, code=201)

    def test_dual_approval_audit_and_snapshot(self):
        task = self.submit()
        self.assertEqual(task["approval"]["required"], 2)
        url = "/jobs/1/decision"
        self.call(url, "a-review", self.yes, 409)
        with patch.dict(governance.POLICY["scenarios"], logistics=1):
            first = self.call(url, "b-review", self.yes)
        self.assertEqual(first["status"], "pending")
        self.assertEqual(first["attempts"], [])
        self.call(url, "b-review", self.yes, 409)
        self.call(url, "a-submit", self.yes, 403)
        with runtime.connect(self.db + ".org.ops.db") as db:
            self.assertEqual(
                db.execute("SELECT count(*) FROM shipments").fetchone()[0], 0
            )
        final = self.call(url, "c-review", self.yes)
        self.assertEqual(final["status"], "done")
        events = self.call("/audit?job=1", "d-admin")
        self.assertEqual(
            [(e["member"], e["action"]) for e in reversed(events)],
            [
                ("alice", "submitted"),
                ("bob", "approved"),
                ("cai", "approved"),
                ("cai", "executed"),
            ],
        )
        self.assertNotIn("外箱", str(events))
        self.assertNotIn("a-submit", str(events))
        self.assertEqual(self.call("/audit", "hr-admin"), [])
        self.call("/audit", "b-review", code=403)
        self.assertEqual(len(self.call("/audit?before=3", "d-admin")), 2)

    def test_rejection_after_first_vote(self):
        self.submit()
        self.call("/jobs/1/decision", "b-review", self.yes)
        self.assertEqual(
            self.call("/jobs/1/decision", "c-review", {"approved": False})["status"],
            "rejected",
        )
        self.call("/jobs/1/decision", "c-review", self.yes, 409)

    def test_concurrent_votes_execute_once(self):
        self.submit()
        with ThreadPoolExecutor(2) as pool:
            list(
                pool.map(
                    lambda who: self.call("/jobs/1/decision", who, self.yes),
                    ["b-review", "c-review"],
                )
            )
        self.assertEqual(len(self.call("/jobs/1")["attempts"]), 1)
        with runtime.connect(self.db + ".org.ops.db") as db:
            self.assertEqual(
                db.execute("SELECT count(*) FROM shipments").fetchone()[0], 1
            )

    def test_thread_and_submitter_visibility(self):
        data = {"scenario": "training", "text": "课程归档", "thread": "shared"}
        self.call("/jobs", body=data, code=201)
        self.call("/jobs/1/decision", "b-review", self.yes)
        self.call("/jobs/1", "b-submit", code=409)
        self.assertEqual(self.call("/overview", "b-submit")["recent"], [])
        second = self.call("/jobs", "b-submit", data, 201)
        self.assertEqual(second["context"]["memory"], [])
        self.assertEqual(
            len(self.call("/jobs", body=data, code=201)["context"]["memory"]), 1
        )

    def test_queue_batch_and_keys(self):
        key = self.call("/queue", body=self.data, code=202)["id"]
        self.call("/queue/" + key, "b-submit", code=409)
        other = self.call("/queue", "b-submit", self.data, 202)["id"]
        self.assertNotEqual(key, other)
        q.once()
        q.once()
        job = self.call("/queue/" + key)["job"]
        self.assertEqual(self.call(f"/jobs/{job}")["approval"]["owner"], "alice")
        b = self.call("/batches", body={"items": [self.data]}, code=202)["id"]
        self.assertEqual(self.call("/batches", "b-submit"), [])
        self.call("/batches/" + b + "/cancel", "b-submit", {}, 409)
        self.call("/batches/" + b + "/pause", body={})
        resumed = self.call("/batches/" + b + "/resume", body={})
        self.assertEqual(
            [x["action"] for x in resumed["controls"]], ["resume", "pause", "create"]
        )
        q.batch_once()
        j = self.call("/batches/" + b)["jobs"][0]
        self.call(f"/jobs/{j}/decision", "a-review", self.yes, 409)
        self.assertEqual(self.call(f"/jobs/{j}")["approval"]["required"], 2)

    def test_budget_audit_and_conflict(self):
        data = {"expected": 0, "limit_cny": "10", "reserve_cny": "1"}
        self.call("/budget", "d-admin", data, method="PUT")
        self.call("/budget", "d-admin", data, 409, "PUT")
        self.call(
            "/budget",
            "d-admin",
            data | {"expected": 1, "limit_cny": "20"},
            method="PUT",
        )
        log = self.call("/audit", "d-admin")
        self.assertEqual(len(log), 2)
        self.assertEqual(log[0]["detail"]["previous"]["limit_cny"], "10")
        self.assertEqual(log[0]["detail"]["limit_cny"], "20")
        self.assertEqual(log[0]["member"], "dana")

    def test_retry_and_config_events(self):
        self.submit()
        self.call("/jobs/1/decision", "b-review", self.yes)
        with patch.dict(runtime.TOOLS, shipment=("test", lambda db, text: 1 / 0)):
            self.assertEqual(
                self.call("/jobs/1/decision", "c-review", self.yes)["status"], "failed"
            )
        self.call("/jobs/1/retry", "a-review", {}, 409)
        self.assertEqual(self.call("/jobs/1/retry", "c-review", {})["status"], "done")
        self.call("/tools/note", "d-admin", {"enabled": False}, method="PUT")
        self.call("/versions/training", "d-admin", {"expected": 0})
        actions = [e["action"] for e in self.call("/audit", "d-admin")]
        self.assertEqual(
            actions[:4], ["version_saved", "tool_changed", "executed", "retry"]
        )
        self.assertEqual(actions.count("approved"), 2)

    def test_member_mode_invalid_config(self):
        with patch.dict(os.environ, WORKFLOW_MEMBERS="{}"):
            self.call("/overview", code=503)
        self.call("/overview", "unknown", code=401)
