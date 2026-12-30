"""Reporting boundaries and role-scoped dashboard integration."""

import json
import os
import tempfile
import unittest
from contextlib import closing
from datetime import UTC, datetime
from unittest.mock import patch

from fastapi.testclient import TestClient

import dashboard
import runtime
from api import app


class Analytics(unittest.TestCase):
    def setUp(self):
        self.db = self.enterContext(closing(runtime.connect(":memory:")))
        self.now = datetime(2026, 4, 30, 16, 10, tzinfo=UTC)

    def add(self, status, at="2026-04-30 16:00:00"):
        return self.db.execute(
            "INSERT INTO jobs(status,created) VALUES(?,?)", (status, at)
        ).lastrowid

    def report(self, status="pending", offset=0):
        return dashboard.report(self.db, 1, status, offset, self.now)

    def test_midnight_and_old_pending(self):
        old = self.add("pending", "2026-04-30 15:59:59")
        self.add("done")
        data = self.report()
        self.assertEqual(data["trend"], [{"date": "2026-05-01", "total": 1, "done": 1}])
        self.assertEqual(data["counts"]["pending"], 0)
        self.assertEqual(data["backlog"]["pending"], 1)
        self.assertEqual(data["tasks"][0]["job"], old)
        self.assertEqual(data["tasks"][0]["age_minutes"], 10)

    def test_empty_and_pagination(self):
        self.assertIsNone(self.report()["execution"]["rate"])
        self.assertEqual(self.report()["total"], 0)
        ids = [self.add("pending") for _ in range(10)]
        self.assertEqual(
            [t["job"] for t in self.report()["tasks"] + self.report(offset=8)["tasks"]],
            ids,
        )

    def test_failures_and_retries(self):
        j = self.add("done")
        self.db.executemany(
            "INSERT INTO attempts VALUES(?,?,?,?,?,?)",
            [(j, 1, 0, 9, 0, "mock failure"), (j, 2, 1, 15, 1, "ok")],
        )
        self.db.execute(
            "INSERT INTO context VALUES(?,?)",
            (
                j,
                json.dumps(
                    {
                        "usage": [
                            {"calls": 3, "input": 68, "output": 0},
                            {"calls": 1, "input": None, "output": 2},
                        ]
                    }
                ),
            ),
        )
        d = self.report("failed")
        self.assertEqual(d["tasks"], [])
        self.assertEqual(d["total"], 1)
        self.assertEqual(
            d["execution"],
            {
                "attempts": 2,
                "success": 1,
                "rate": 50.0,
                "mean_ms": 12.0,
                "recovered": 1,
                "failures": [("mock failure", 1)],
            },
        )
        self.assertEqual(
            d["tokens"], {"calls": 4, "input": 68, "output": 2, "unknown": 1}
        )

    def test_api_visibility(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(
            patch.dict(
                os.environ,
                TASK_DB=tmp + "/test.db",
                AGENT_RAG="tags",
                LOCAL_MODEL="",
                WORKFLOW_MEMBERS=json.dumps(
                    {
                        "org.ops": {
                            "a": {"submitter": "sa"},
                            "b": {"submitter": "sb"},
                            "staff": {"reviewer": "rr"},
                        },
                        "org.other": {"staff": {"admin": "aa"}},
                    }
                ),
            )
        )
        c = self.enterContext(TestClient(app))

        def auth(key):
            return {"Authorization": "Bearer " + key}

        def view(key):
            r = c.get("/dashboard?status=held", headers=auth(key))
            self.assertEqual(r.status_code, 200, r.text)
            return r.json()

        self.assertEqual(c.get("/dashboard").status_code, 401)
        for invalid in ("days=91", "days=0", "offset=-1", "status=done"):
            self.assertEqual(
                c.get("/dashboard?" + invalid, headers=auth("sa")).status_code, 422
            )
        response = c.post(
            "/jobs",
            json={"scenario": "training", "text": "今天天气如何"},
            headers=auth("sa"),
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(view("sa")["total"], 1)
        self.assertIsNone(view("sa")["budget"])
        self.assertEqual(view("sb")["tasks"], [])
        self.assertEqual(view("sb")["total"], 0)
        self.assertEqual(view("aa")["total"], 0)
        self.assertEqual(view("rr")["backlog"]["held"], 1)
        self.assertNotIn("今天天气如何", str(view("rr")))
