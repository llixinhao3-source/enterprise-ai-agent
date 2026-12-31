import json
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from fastapi.testclient import TestClient

import budget
import resource_center as rc
import service
from api import app


class Resources(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        members = {
            "org.ops": {
                "boss": {"admin": "a"},
                "staff": {"submitter": "s", "reviewer": "r"},
            },
            "org.hr": {"boss": {"admin": "b"}},
        }
        self.enterContext(
            patch.dict(
                os.environ,
                TASK_DB=tmp + "/db",
                WORKFLOW_MEMBERS=json.dumps(members),
                MONTHLY_MODEL="fixture",
                MODEL_ROUTES='{"backup":[{"model":"fixture","protocol":"ollama"}]}',
                MODEL_PRICES='{"fixture":{"input":"1","output":"2"}}',
            )
        )
        self.client = self.enterContext(TestClient(app))

    def req(self, path="/resources", role="a", body=None, status=200):
        method = (
            "GET" if body is None else "POST" if path.startswith("/library") else "PUT"
        )
        r = self.client.request(
            method, path, json=body, headers={"Authorization": "Bearer " + role}
        )
        self.assertEqual(r.status_code, status, r.text[:200])
        return r.json()

    def test_access(self):
        self.req(role="s", status=403)
        rule = {"cap": 1, "expected": 0, "stages": ["monthly"], "routes": {}}
        self.req("/resources/staff", body=rule)
        self.req("/resources/staff", body=rule, status=409)
        self.req("/resources/unknown", body=rule, status=409)
        self.req(
            "/resources/*",
            body=dict(rule, routes={"operations": "missing"}),
            status=409,
        )
        self.assertEqual(
            self.req(
                "/resources/*", body=dict(rule, cap=3, routes={"operations": "backup"})
            )["policies"]["*"]["routes"],
            {"operations": "backup"},
        )
        self.req(
            "/budget", body={"expected": 0, "limit_cny": "1", "reserve_cny": "0.1"}
        )

        def generate(alias, prompt, choices, usage):
            usage.append(
                {
                    "kind": "generation",
                    "model": alias,
                    "input": 100,
                    "output": 10,
                    "refused": [{"status": 404}],
                }
            )
            return "经营月报"

        q = {"period": "2026-12", "question": "私密原文"}
        path = "/library/operations/files/monthly"
        with patch("model_gateway.generate", side_effect=generate) as gen:
            result = self.req(path, "s", q)
            self.req(path, "r", q, 429)
            self.req(path, "r", {"period": "2026-12"})
            self.req("/resources/staff", body=dict(rule, cap=10, expected=1, stages=[]))
            self.req(path, "s", q, 429)
            gen.assert_called_once()
        d = self.req()
        self.assertEqual(d["policies"]["staff"]["used"], 1)
        self.assertEqual(d["totals"]["switched"], 1)
        self.assertEqual(d["budget"]["spent_cny"], "0.00012")
        self.assertEqual(d["audit"][-1]["id"], result["trace"])
        self.assertNotIn("私密原文", str(d))
        self.assertFalse(self.req(role="b")["audit"])

    def test_atomic(self):
        with service.database() as db:
            rc.configure(db, "*", 0, 1, list(rc.STAGES), {})
            budget.configure(db, 0, "1", "0.1")

        def run(_):
            try:
                with rc.track(service.database, "monthly") as rows:
                    rows.append({"kind": "generation", "input": None, "output": None})
                return True
            except budget.BudgetExceeded:
                return False

        with ThreadPoolExecutor(6) as pool:
            self.assertEqual(sum(pool.map(run, range(12))), 1)
        with service.database() as db:
            self.assertEqual(budget.summary(db)["held_cny"], "0.1")
            self.assertEqual(rc.summary(db)["totals"]["denied"], 11)

    def test_skipped(self):
        with service.database() as db:
            budget.configure(db, 0, "1", "0.1")
        with rc.track(service.database, "reviewer"):
            pass
        with service.database() as db:
            self.assertEqual(rc.summary(db)["policies"]["*"]["used"], 0)
            self.assertEqual(budget.summary(db)["held_cny"], "0")
