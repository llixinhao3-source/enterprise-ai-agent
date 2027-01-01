import json
import os
import unittest
from unittest.mock import patch

import demo_dispatch
import service
import test_model_policy
from dispatch_policy import preview


class Dispatch(unittest.TestCase):
    setUp = test_model_policy.Routing.setUp
    put = test_model_policy.Routing.put

    def test_samples(self):
        rows = demo_dispatch.samples()
        self.assertEqual(
            [r["target"] for r in rows],
            ["expert", "expert", "expert", None, "standard", None],
        )
        self.assertEqual(rows[0]["advanced"]["cny"], "0.0036")
        self.assertEqual(rows[1]["reasons"], ["场景关注词"])
        self.assertIsNone(rows[4]["advanced"]["cny"])

    def test_runtime(self):
        self.put()
        original = service.dispatch
        calls = []

        def fake(role, data):
            if role != "selector":
                return original(role, data)
            calls.append(data["model"])
            return {"choice": "仅主动作", "usage": []}

        os.environ["MODEL_PRICES"] = (
            '{"alpha":{"input":"6","output":"12"},"beta":{"input":"3","output":"6"}}'
        )
        with patch.object(service, "dispatch", fake):
            for scope, expected in [
                ("", "base"),
                ("support", "base"),
                ("logistics", "deep"),
            ]:
                os.environ["PLANNER_COST_SCENES"] = scope
                rows = self.client.get("/resources").json()["dispatch"]
                self.assertEqual(len(rows), 2)
                self.assertEqual(rows[0]["target"], expected)
                self.assertEqual(calls.count(expected), 0 if scope != "support" else 1)
                job = self.client.post(
                    "/jobs",
                    json={
                        "scenario": "logistics",
                        "auto_plan": True,
                        "text": rows[0]["text"],
                    },
                ).json()
                route = job["context"]["model_route"]
                self.assertEqual(route["alias"], expected)
                self.assertEqual(calls[-1], expected)
            self.assertEqual(route["comparison"]["advanced"]["cny"], "0.0048")
            self.assertEqual(calls, ["base", "base", "deep"])

    def test_limits(self):
        config = self.put()
        os.environ.update(
            INFERENCE_ESCALATE_SIMPLE="1", PLANNER_COST_SCENES="logistics"
        )
        policy = {"stages": ["selector"], "used": 1, "cap": 2}
        info = {"policies": {"*": policy}, "budget": {"enabled": False}}
        health = {
            "policy": {"requests_per_minute": 1},
            "routes": [
                {
                    "stage": "selector",
                    "alias": "base",
                    "last_minute": 1,
                    "state": "closed",
                }
            ],
        }

        def trial(text="登记"):
            return preview("logistics", text, config, info, health)["target"]

        self.assertEqual(trial(), "deep")
        health["routes"][0]["alias"] = "deep"
        self.assertIsNone(trial("索赔"))
        policy["cap"] = 1
        self.assertIsNone(trial())
        policy.update(stages=[], cap=None)
        self.assertIsNone(trial())

    def test_chained_and_removed(self):
        self.put()
        os.environ["PLANNER_COST_SCENES"] = "logistics"
        self.routes["deep"] += self.routes["base"]
        os.environ["MODEL_ROUTES"] = json.dumps(self.routes)
        self.assertIn(
            "备用", self.client.get("/resources").json()["dispatch"][0]["reason"]
        )
        os.environ["MODEL_ROUTES"] = "{}"
        self.assertIn("error", self.client.get("/resources").json()["dispatch"][0])
