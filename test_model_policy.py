import json
import os
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import evidence
import model_policy
import service
from api import app


class Routing(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.routes = {
            "base": [{"protocol": "ollama", "model": "alpha"}],
            "deep": [{"protocol": "chat", "model": "beta"}],
        }
        self.enterContext(
            patch.dict(
                os.environ,
                TASK_DB=tmp + "/db",
                LOCAL_MODEL="",
                AGENT_RAG="tags",
                MODEL_ROUTES=json.dumps(self.routes),
                AGENT_PLANNERS='{"default":"base"}',
                MODEL_PRICES='{"beta":{"input":"3","output":"6"}}',
            )
        )
        self.client = self.enterContext(TestClient(app))
        self.url = "/gateways/planners/logistics"
        self.policy = {"expected": 0, "simple": "base", "complex_route": "deep"}

    def put(self, code=200, **kw):
        r = self.client.put(self.url, json=self.policy | kw)
        self.assertEqual(r.status_code, code, r.text)
        return r.json()

    def test_validation(self):
        self.put(409, simple="unknown")
        self.put(409, simple="")
        self.put(422, model="rogue")
        self.put()
        self.put(409)
        self.put(expected=1, simple="", complex_route="")
        self.assertEqual(
            self.client.get("/gateways").json()["model_policies"]["logistics"][
                "revision"
            ],
            2,
        )

    def test_isolation(self):
        os.environ["WORKFLOW_MEMBERS"] = json.dumps(
            {
                "org.a": {
                    "a": {"admin": "admin", "submitter": "submit", "reviewer": "review"}
                },
                "org.b": {"b": {"admin": "other"}},
            }
        )
        for key in ("review", "submit", "admin"):
            r = self.client.put(
                self.url, json=self.policy, headers={"Authorization": "Bearer " + key}
            )
            self.assertEqual(r.status_code, 200 if key == "admin" else 403)
        view = self.client.get(
            "/gateways", headers={"Authorization": "Bearer other"}
        ).json()
        self.assertEqual(view["model_policies"]["logistics"]["revision"], 0)

    def test_tiers(self):
        p = self.put()
        for text, extras, dialogue in [
            ("货物索赔", [], None),
            ("长" * 80, [], None),
            ("延误", ["ticket"], None),
            ("补充", [], {"answer": "a"}),
        ]:
            self.assertEqual(
                model_policy.select(p, "logistics", text, extras, dialogue, "base")[0],
                "deep",
            )
        self.assertEqual(
            model_policy.select(p, "support", "货物索赔", [], None, "base")[0], "base"
        )
        with patch.dict(os.environ, MODEL_ROUTES="{}"), self.assertRaises(ValueError):
            model_policy.select(p, "logistics", "延误", [], None, "base")

    def test_realized_cost(self):
        self.put()
        original = service.dispatch
        picked = []

        def run(role, data):
            if role != "selector":
                return original(role, data)
            picked.append(data["model"])
            return {
                "choice": "仅主动作",
                "usage": [
                    {
                        "model": "beta",
                        "kind": "generation",
                        "input": 100,
                        "output": 10,
                        "calls": 1,
                        "refused": [{"status": 404, "model": "alpha"}],
                    }
                ],
            }

        with patch.object(service, "dispatch", run):
            for text in ("运单延误请登记", "外箱破损涉及索赔请登记", "运输没有延误"):
                job = self.client.post(
                    "/jobs",
                    json={"scenario": "logistics", "auto_plan": True, "text": text},
                ).json()
                self.assertEqual(job["attempts"], [])
                if job["status"] == "pending":
                    self.assertEqual(
                        job["context"]["usage"][0]["estimated_cny"], "0.00036"
                    )
                    self.assertEqual(job["context"]["model_route"]["alias"], picked[-1])
                else:
                    self.assertIsNone(job["context"]["model_route"])
        self.assertEqual(picked, ["base", "deep"])
        m = self.client.get("/gateways").json()["model_metrics"]["beta"]
        self.assertEqual((m["calls"], m["fallbacks"], m["cny"]), (2, 2, "0.00072"))

    def test_prices(self):
        row = {"kind": "generation", "model": "alpha", "input": 100, "output": 5}
        with patch.dict(os.environ, GEN_INPUT_CNY_PER_M="1", GEN_OUTPUT_CNY_PER_M="1"):
            self.assertIsNone(evidence.price([row])[0]["estimated_cny"])
            with patch.dict(os.environ, MODEL_PRICES=""):
                self.assertEqual(evidence.price([row])[0]["estimated_cny"], "0.000105")
        for value in ('{"a":{"input":"1","output":"NaN"}}', "[]", '{"a":{}}'):
            with (
                patch.dict(os.environ, MODEL_PRICES=value),
                self.assertRaises(ValueError),
            ):
                model_policy.rates()
