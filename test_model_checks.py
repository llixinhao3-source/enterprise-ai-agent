import json
import os
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import model_checks as checks
import model_gateway
from api import app


class Checks(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(
            patch.dict(
                os.environ,
                TASK_DB=folder + "/tasks",
                MONTHLY_MODEL="a",
                MONTHLY_CANDIDATE="b",
                MODEL_ROUTES="{}",
                MODEL_PRICES=json.dumps(
                    {m: {"input": "1", "output": "2"} for m in "ab"}
                ),
                WORKFLOW_MEMBERS=json.dumps(
                    {
                        "org.ops": {
                            "manager": {"admin": "admin"},
                            "user": {"submitter": "user"},
                        },
                        "org.hr": {"manager": {"admin": "other"}},
                    }
                ),
            )
        )
        self.client = self.enterContext(TestClient(app))
        self.inventory = self.enterContext(
            patch("model_checks.identities", return_value={"a": "A", "b": "B"})
        )
        self.wrong = False
        self.enterContext(patch("model_gateway.generate", side_effect=self.generate))

    def generate(self, alias, prompt, choices, usage):
        usage.append(
            {
                "kind": "generation",
                "model": alias,
                "input": 100,
                "output": 5,
                "protocol": "ollama",
                "refused": [],
            }
        )
        answer = dict(checks.POLICY["cases"]).get(
            prompt.splitlines()[-1].split("：", 1)[-1], "经营月报"
        )
        if self.wrong and alias == "b" and answer == "不支持":
            return "经营月报"
        return answer

    def call(self, path="", body=None, status=200, role="admin"):
        r = self.client.request(
            "GET" if body is None else "POST",
            path if path.startswith("/library") else "/model-checks" + path,
            json=body,
            headers={"Authorization": "Bearer " + role},
        )
        self.assertEqual(r.status_code, status, r.text[:200])
        return r.json()

    def test_live(self):
        live = "/library/operations/files/monthly"
        data = {"period": "2026-12", "question": "私密问题示例"}
        trace = self.call(live, data, role="user")["trace"]
        d = self.call()
        self.assertNotIn("私密", str(d))
        self.assertEqual(d["traces"][0]["id"], trace)
        self.assertEqual(d["stats"]["tokens"], 105)
        self.assertEqual(d["stats"]["cny"], "0.00011")
        self.assertFalse(self.call(role="other")["traces"])
        self.call(status=403, role="user")
        self.call("/evaluate", {}, 403, "user")
        with patch(
            "model_gateway.generate", side_effect=model_gateway.ModelError("test")
        ):
            self.call(live, data, 409, "user")
        self.assertEqual(self.call()["stats"]["errors"], 1)

    def test_release(self):
        d = self.call("/evaluate", {})
        self.assertTrue(d["promote"])
        self.assertEqual(d["stats"]["count"], 0)
        publish = {"expected": 0, "run": d["latest"]["id"], "action": "promote"}
        self.call("/release", publish, 403, "user")
        self.call("/release", publish, 409, "other")
        self.inventory.return_value = {"a": "A", "b": "changed"}
        self.call("/release", publish, 409)
        self.inventory.return_value = {"a": "A", "b": "B"}
        self.assertEqual(self.call("/release", publish)["active"], "b")
        self.call("/release", publish, 409)
        self.assertEqual(
            self.call(
                "/library/operations/files/monthly",
                {"period": "2026-12", "question": "问题"},
            )["model"],
            "b",
        )
        d = self.call("/release", {"expected": 1, "action": "rollback"})
        self.assertEqual((d["revision"], d["active"]), (2, "a"))
        self.call("/release", dict(publish, expected=2), 409)

    def test_decline(self):
        self.wrong = True
        d = self.call("/evaluate", {})
        self.assertFalse(d["promote"])
        self.assertEqual(d["latest"]["results"][1]["unsafe"], 3)
        self.call(
            "/release",
            {"expected": 0, "run": d["latest"]["id"], "action": "promote"},
            409,
        )

    def test_incomplete(self):
        self.call("/evaluate", {})
        with patch(
            "model_gateway.generate", side_effect=model_gateway.ModelError("test")
        ):
            self.call("/evaluate", {}, 409)
        self.assertFalse(self.call()["promote"])

    def test_cost_unknown(self):
        row = {"input": None, "output": None, "ms": 3, "status": "ok", "cny": None}
        self.assertIsNone(checks.stats([row])["cny"])
        self.assertEqual(checks.stats([row])["unknown_tokens"], 1)
