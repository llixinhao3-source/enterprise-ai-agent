"""Budget admission and settlement across API, queue and workspaces."""

import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from fastapi.testclient import TestClient

import budget
import jobqueue
import service
from api import app


class BudgetTests(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(
            patch.dict(
                os.environ,
                TASK_DB=tmp + "/test.db",
                AGENT_RAG="tags",
                LOCAL_MODEL="",
                QUEUE_DSN="",
                GEN_INPUT_CNY_PER_M="1",
                GEN_OUTPUT_CNY_PER_M="2",
                WORKFLOW_SPACES='{"a.it":{"submitter":"sa","reviewer":"ra","admin":"aa"},'
                '"b.it":{"submitter":"sb","reviewer":"rb","admin":"ab"}}',
            )
        )
        self.client = self.enterContext(TestClient(app))
        self.data = {"scenario": "support", "text": "电脑故障"}

    def call(self, path="/budget", body=None, actor="sa", status=200, **headers):
        method = "GET" if body is None else ("PUT" if path == "/budget" else "POST")
        response = self.client.request(
            method,
            path,
            json=body,
            headers={"Authorization": "Bearer " + actor, **headers},
        )
        self.assertEqual(response.status_code, status, response.text)
        return response.json()

    def test_admin_scope_revision_and_rule_only(self):
        policy = {"expected": 0, "limit_cny": "0", "reserve_cny": "0.1"}
        self.call(body=policy, status=403)
        self.call(body=policy, actor="ra", status=403)
        for invalid in ("-1", "1e7", "NaN", "0.0000001"):
            self.call(body=policy | {"limit_cny": invalid}, actor="aa", status=409)
        self.call(body=policy | {"reserve_cny": "0"}, actor="aa", status=409)
        self.call(body=policy, actor="aa")
        self.call(body=policy, actor="aa", status=409)
        self.assertFalse(self.call(actor="sb")["enabled"])
        self.assertEqual(self.call("/jobs", self.data, status=201)["status"], "pending")
        with (
            patch.dict(os.environ, AGENT_RAG="bge-zh"),
            patch.object(service, "dispatch") as run,
        ):
            self.call("/jobs", self.data, status=429)
            run.assert_not_called()
        self.assertEqual(self.call()["unsettled"], 0)

    def test_parallel_reservations(self):
        with service.database() as db:
            budget.configure(db, 0, "0.03", "0.01")

        def submit(_):
            with service.database() as db:
                try:
                    return budget.reserve_stage(db, "reviewer")
                except budget.BudgetExceeded:
                    return None

        with ThreadPoolExecutor(8) as pool:
            ids = [n for n in pool.map(submit, range(24)) if n is not None]
        self.assertEqual(len(set(ids)), 3)
        with service.database() as db:
            self.assertEqual(budget.summary(db)["held_cny"], "0.03")
            for n in ids:
                budget.settle(db, n, [{"estimated_cny": "0.002"}])
                budget.settle(db, n, [{"estimated_cny": "1"}])
            self.assertEqual(budget.summary(db)["remaining_cny"], "0.024")

    def test_month_boundary_and_overrun(self):
        with (
            service.database() as db,
            patch.object(budget, "month", return_value="2026-12") as period,
        ):
            budget.configure(db, 0, "0.1", "0.1")
            n = budget.reserve_stage(db, "retriever")
            period.return_value = "2027-01"
            budget.settle(db, n, [{"estimated_cny": "0.1000001"}])
            self.assertEqual(budget.summary(db)["remaining_cny"], "0.1")
            period.return_value = "2026-12"
            self.assertEqual(budget.summary(db)["over_cny"], "0.000001")
            with self.assertRaises(budget.BudgetExceeded):
                budget.reserve_stage(db, "reviewer")

    def test_unpriced_and_failed_stages_stay_reserved(self):
        with service.database() as db:
            budget.configure(db, 0, "0.2", "0.1")
        with patch.dict(os.environ, LOCAL_MODEL="fixture", GEN_INPUT_CNY_PER_M=""):
            with patch.object(
                service,
                "dispatch",
                return_value={
                    "usage": [{"kind": "generation", "input": 3, "output": 0}]
                },
            ):
                service.metered("reviewer", {})
            with (
                patch.object(
                    service, "dispatch", side_effect=service.WorkerUnavailable()
                ),
                self.assertRaises(service.WorkerUnavailable),
            ):
                service.metered("reviewer", {})
        with service.database() as db:
            self.assertEqual(budget.summary(db)["held_cny"], "0.2")
            self.assertEqual(budget.summary(db)["unsettled"], 2)

    def test_queue_replay_and_budget_block(self):
        self.call(
            body={"expected": 0, "limit_cny": "0.001", "reserve_cny": "0.001"},
            actor="aa",
        )

        def enqueue(key):
            return self.call(
                "/queue", self.data, status=202, **{"Idempotency-Key": key}
            )

        first = enqueue("first")
        original = service.dispatch

        def review(role, data):
            if role != "reviewer":
                return original(role, data)
            return {
                "verdict": "pass",
                "reason": "",
                "usage": [
                    {
                        "kind": "generation",
                        "model": "fixture",
                        "input": 100,
                        "output": 20,
                        "calls": 1,
                    }
                ],
            }

        with (
            patch.dict(os.environ, LOCAL_MODEL="fixture"),
            patch.object(service, "dispatch", side_effect=review),
        ):
            self.assertTrue(jobqueue.once())
            self.assertEqual(enqueue("first"), {"id": first["id"], "state": "ready"})
            second = enqueue("second")
            self.assertTrue(jobqueue.once())
            self.assertFalse(jobqueue.once())
        self.assertEqual(self.call("/queue/" + second["id"])["state"], "budget_blocked")
        self.assertEqual(self.call()["spent_cny"], "0.00014")
        self.assertEqual(self.call()["stages"]["reviewer"]["attempts"], 1)
        self.assertEqual(self.call("/overview")["recent"], [[1, "pending"]])

    def test_unused_model_releases_reservation(self):
        with service.database() as db, patch.dict(os.environ, LOCAL_MODEL="unused"):
            budget.configure(db, 0, "1", "1")
            job = service.propose("support", "天气情况")
            self.assertEqual(service.inspect_job(job)["status"], "held")
            self.assertEqual(budget.summary(db)["remaining_cny"], "1")

    def test_retrieval_cost_survives_review_block(self):
        with service.database() as db:
            budget.configure(db, 0, "0.001", "0.001")

        def fake(role, data):
            if role == "retriever":
                return {"usage": [{"kind": "embedding", "input": 68, "output": 0}]}
            if role == "planner":
                return {}
            self.fail("review must not start")

        with (
            patch.dict(
                os.environ,
                LOCAL_MODEL="fixture",
                AGENT_RAG="bge-zh",
                EMBED_INPUT_CNY_PER_M="1",
            ),
            patch.object(service, "dispatch", side_effect=fake),
            self.assertRaises(budget.BudgetExceeded),
        ):
            service.propose("support", "电脑故障")
        with service.database() as db:
            state = budget.summary(db)
            self.assertEqual(state["stages"]["retriever"]["spent_cny"], "0.000068")
            self.assertEqual(state["remaining_cny"], "0.000932")
            self.assertNotIn("reviewer", state["stages"])
