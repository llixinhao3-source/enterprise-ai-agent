"""Test planner boundaries without serving a model."""

import json
import os
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import jobqueue
import planning
import service
from api import app


class Planning(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(
            patch.dict(
                os.environ,
                TASK_DB=tmp + "/test.db",
                QUEUE_DSN="",
                AGENT_RAG="tags",
                LOCAL_MODEL="",
                AGENT_PLANNERS=json.dumps({"default": "small", "logistics": "special"}),
                GEN_INPUT_CNY_PER_M="1",
                GEN_OUTPUT_CNY_PER_M="2",
            )
        )
        self.c = self.enterContext(TestClient(app))
        self.data = {
            "scenario": "logistics",
            "text": "外箱破损，登记后另建工单",
            "auto_plan": True,
        }
        self.picks = []
        self.extra = ["ticket"]
        original = service.dispatch

        def dispatch(role, data):
            if role != "selector":
                return original(role, data)
            self.picks.append(data["model"])
            choice = next(
                (
                    k
                    for k, v in planning.choices(data["scenario"]).items()
                    if v == self.extra
                ),
                "invalid",
            )
            return {
                "choice": choice,
                "usage": [
                    {
                        "kind": "generation",
                        "model": data["model"],
                        "input": 100,
                        "output": 10,
                        "calls": 1,
                    }
                ],
            }

        self.enterContext(patch.object(service, "dispatch", side_effect=dispatch))

    def submit(self, code=201, **changes):
        res = self.c.post("/jobs", json=self.data | changes)
        self.assertEqual(res.status_code, code, res.text)
        return res.json()

    def test_route_plan_and_human_gate(self):
        j = self.submit()
        self.assertEqual(j["status"], "pending")
        self.assertEqual(j["steps"], [["shipment", 3], ["ticket", 2]])
        self.assertEqual(j["attempts"], [])
        self.assertEqual(j["context"]["selection"]["model"], "special")
        with service.database() as db:
            self.assertEqual(
                db.execute("SELECT count(*) FROM shipments").fetchone()[0], 0
            )
        self.assertEqual(
            self.c.post("/jobs/1/decision", json={"approved": True}).json()["status"],
            "done",
        )
        self.extra = []
        self.submit(scenario="training", text="培训完成，请归档")
        self.assertEqual(self.picks, ["special", "small"])

    def test_rules_and_manual_steps(self):
        for text in ["运输没有延误", "外箱破损怎么处理？", "无关信息"]:
            self.assertEqual(self.submit(text=text)["status"], "held")
        self.submit(409, revision=1)
        self.submit(409, extra=["ticket"])
        self.submit(auto_plan=False)
        with patch.dict(os.environ, AGENT_PLANNERS="{}"):
            self.submit(409)
        self.assertEqual(self.picks, [])

    def test_unsupported_or_denied_actions(self):
        self.extra = ["report"]
        self.submit(409)
        self.extra = ["ticket"]
        self.assertEqual(
            self.submit(text="运输延误，请登记，不建工单")["status"], "held"
        )
        self.assertEqual(self.submit(text="外箱破损，请登记")["status"], "held")
        self.extra = None
        self.assertEqual(self.submit()["status"], "held")
        self.extra = ["ticket"]
        self.c.put("/tools/ticket", json={"enabled": False})
        self.submit(409)

    def test_budget_and_queue_replay(self):
        self.c.put(
            "/budget",
            json={"limit_cny": "0.001", "reserve_cny": "0.001", "expected": 0},
        )

        def enqueue():
            return self.c.post(
                "/queue", json=self.data, headers={"Idempotency-Key": "demo"}
            ).json()

        key = enqueue()["id"]
        self.assertTrue(jobqueue.once())
        self.assertEqual(enqueue(), {"id": key, "state": "ready"})
        self.assertFalse(jobqueue.once())
        self.assertEqual(
            self.c.get("/budget").json()["stages"]["selector"]["spent_cny"], "0.00012"
        )
        self.submit(429)
        self.assertEqual(self.picks, ["special"])

    def test_batch_planner(self):
        r = self.c.post(
            "/batches",
            json={"items": [self.data]},
            headers={"Idempotency-Key": "batch"},
        )
        self.assertEqual(r.status_code, 202)
        jobqueue.batch_once()
        self.assertEqual(
            self.c.get("/jobs/1").json()["context"]["selection"]["model"], "special"
        )
