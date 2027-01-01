"""Simulated provider failures with real workspace storage."""

import io
import json
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient

import model_gateway as gateway
import route_guard as guard
import service
import workspace
from api import app


class Guard(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(
            patch.dict(
                os.environ,
                TASK_DB=tmp + "/db",
                AGENT_RAG="tags",
                AGENT_PLANNERS='{"default":"alpha"}',
                LOCAL_MODEL="",
                MODEL_ROUTES="{}",
                INFERENCE_REQUESTS_PER_MINUTE="60",
                INFERENCE_FAILURE_THRESHOLD="2",
                INFERENCE_TIMEOUT_SECONDS="5",
                INFERENCE_COOLDOWN_SECONDS="15",
            )
        )
        self.key = ("selector", "alpha")
        self.rules = guard.policy()
        self.database = service.database

    def snapshot(self):
        with self.database() as db:
            return guard.snapshot(db)["routes"]

    def fail(self):
        with (
            self.assertRaises(gateway.ModelError),
            guard.protect(self.database, *self.key),
        ):
            raise gateway.ModelError("simulated")

    def test_breaker_and_one_probe(self):
        self.fail()
        self.fail()
        self.assertEqual(self.snapshot()[0]["state"], "open")
        with self.assertRaises(guard.Blocked):
            guard.enter(self.database, self.key, self.rules)
        with self.database() as db, db:
            db.execute("UPDATE route_health SET resume=1")
        self.assertEqual(self.snapshot()[0]["state"], "ready")

        def attempt(_):
            try:
                return guard.enter(self.database, self.key, self.rules)
            except guard.Blocked:
                return None

        with ThreadPoolExecutor(6) as pool:
            probes = [x for x in pool.map(attempt, range(6)) if x is not None]
        self.assertEqual(len(probes), 1)
        self.assertEqual(self.snapshot()[0]["state"], "probe")
        guard.finish(self.database, self.key, probes[0], self.rules, "success")
        row = self.snapshot()[0]
        self.assertEqual(
            (row["state"], row["failures"], row["blocked"]), ("closed", 0, 6)
        )

    def test_old_success_does_not_reset_open_circuit(self):
        old = guard.enter(self.database, self.key, self.rules)
        self.fail()
        self.fail()
        guard.finish(self.database, self.key, old, self.rules, "success")
        self.assertEqual(self.snapshot()[0]["state"], "open")
        with self.database() as db, db:
            db.execute("UPDATE route_health SET resume=1")
        self.fail()
        self.assertEqual(self.snapshot()[0]["trips"], 2)

    def test_department_and_route_isolation(self):
        self.fail()
        self.fail()
        with guard.protect(self.database, "selector", "other"):
            pass
        with guard.protect(self.database, "reviewer", "alpha"):
            pass
        token = workspace.scope.set("lab.other")
        try:
            self.assertEqual(self.snapshot(), [])
            with guard.protect(self.database, *self.key):
                pass
        finally:
            workspace.scope.reset(token)
        with self.assertRaises(guard.Blocked):
            guard.enter(self.database, self.key, self.rules)

    def test_minute_window_and_expiry(self):
        self.rules["requests_per_minute"] = 2

        def attempt(_):
            try:
                guard.enter(self.database, self.key, self.rules)
                return 1
            except guard.Blocked:
                return 0

        with ThreadPoolExecutor(6) as pool:
            self.assertEqual(sum(pool.map(attempt, range(6))), 2)
        with self.database() as db, db:
            db.execute("UPDATE route_window SET started=started-61")
        self.assertEqual(attempt(None), 1)
        self.assertEqual(self.snapshot()[0]["last_minute"], 1)

    def test_api_throttles_before_budget_and_provider(self):
        self.fail()
        self.fail()
        with (
            TestClient(app) as client,
            patch.object(service, "_metered", wraps=service._metered) as metered,
        ):
            response = client.post(
                "/jobs",
                json={
                    "scenario": "support",
                    "text": "电脑故障请报修",
                    "auto_plan": True,
                },
            )
            self.assertEqual(response.status_code, 429, response.text[:120])
            self.assertGreater(int(response.headers["Retry-After"]), 0)
            self.assertNotIn("selector", [c.args[0] for c in metered.call_args_list])
            self.assertEqual(
                client.get("/resources").json()["inference"]["routes"][0]["blocked"], 1
            )
        with self.database() as db:
            for table in ["model_slots", "resource_calls", "jobs"]:
                self.assertEqual(
                    db.execute("SELECT count(*) FROM " + table).fetchone()[0], 0
                )

    def test_provider_failure_and_non_model_error(self):
        with patch.object(
            service, "dispatch", side_effect=gateway.ModelError("unconfirmed")
        ):
            for _ in range(2):
                with self.assertRaises(gateway.ModelError):
                    service.metered("selector", {"model": "alpha"})
        self.assertEqual(self.snapshot()[0]["state"], "open")
        with (
            self.assertRaises(ValueError),
            guard.protect(self.database, "selector", "beta"),
        ):
            raise ValueError("quota")
        self.assertEqual(self.snapshot()[1]["failures"], 0)

    def test_late_response_rejected_without_retry(self):
        response = io.BytesIO(json.dumps({"response": '{"decision":"hold"}'}).encode())
        op = Mock(return_value=response)
        with (
            patch.object(gateway.time, "monotonic", side_effect=[0, 1, 6]),
            self.assertRaises(gateway.ModelError),
        ):
            gateway.generate("alpha", "test", ["hold"], [], op)
        self.assertEqual(op.call_count, 1)
        self.assertEqual(op.call_args.kwargs["timeout"], 4)

    def test_invalid_settings(self):
        for val in ("0", "91", "a"):
            with (
                patch.dict(os.environ, INFERENCE_TIMEOUT_SECONDS=val),
                self.assertRaises(ValueError),
            ):
                guard.policy()

    def test_local_escalation_requires_opt_in_and_never_downgrades(self):
        from benchmark_routing import ROUTES

        self.fail()
        self.fail()
        routes = {"alpha": ROUTES["a"], "beta": ROUTES["b"]}
        body = {"scenario": "support", "text": "电脑故障请报修", "auto_plan": True}
        original = service.dispatch
        seen = []

        def dispatch(role, data):
            if role != "selector":
                return original(role, data)
            seen.append(data["model"])
            return {
                "choice": "仅主动作",
                "usage": [
                    {
                        "kind": "generation",
                        "model": "b",
                        "input": 20,
                        "output": 5,
                        "calls": 1,
                    }
                ],
            }

        with (
            patch.dict(
                os.environ,
                MODEL_ROUTES=json.dumps(routes),
                INFERENCE_ESCALATE_SIMPLE="0",
            ),
            TestClient(app) as c,
            patch.object(service, "dispatch", side_effect=dispatch),
        ):
            url = "/gateways/planners/support"
            r = c.put(
                url, json={"expected": 0, "simple": "alpha", "complex_route": "beta"}
            )
            self.assertEqual(r.status_code, 200, r.text)
            self.assertEqual(c.post("/jobs", json=body).status_code, 429)
            os.environ["INFERENCE_ESCALATE_SIMPLE"] = "1"
            r = c.post("/jobs", json=body)
            self.assertEqual(r.status_code, 201, r.text)
            self.assertEqual(r.json()["context"]["model_route"]["original"], "alpha")
            r = c.put(
                url, json={"expected": 1, "simple": "beta", "complex_route": "alpha"}
            )
            self.assertEqual(r.status_code, 200, r.text)
            body["text"] = "电脑反复蓝屏请报修，另存一份笔记。"
            self.assertEqual(c.post("/jobs", json=body).status_code, 429)
            self.assertEqual(seen, ["beta"])
