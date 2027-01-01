import json
import os
import unittest

from fastapi.testclient import TestClient

import demo_recovery
from api import app
from verify_intent import CHALLENGE, ROOT
from verify_reliability import SPACES, isolated


class Recovery(unittest.TestCase):
    def setUp(self):
        self.users = self.enterContext(isolated())[SPACES[0]]
        self.c = self.enterContext(TestClient(app))
        os.environ["AGENT_PLANNERS"] = '{"default":"local"}'
        self.text = CHALLENGE[2][1]

    def post(self, path, data, code=200, who="sam", method="POST"):
        token = next(iter(self.users[who].values()))
        r = self.c.request(
            method, path, headers={"Authorization": "Bearer " + token}, json=data
        )
        self.assertEqual(r.status_code, code, r.text[:240])
        return r.json()

    def test_replay(self):
        self.assertEqual(
            demo_recovery.run(),
            json.loads((ROOT / "recovery/results.json").read_text()),
        )

    def test_employee_batch(self):
        t = self.text + "另存售后笔记。；设备巡检发现机台A-17异响，请登记。"
        p = self.post("/intake/preview", {"text": t})
        self.assertEqual(p["state"], "confirm_reason", p)
        self.assertEqual(len(p["items"]), 2)
        data = {
            "token": "submit-clarification-99",
            "text": t,
            "signature": p["signature"],
        }
        self.post("/intake/confirm", data, 409)
        data["confirm_reason"] = True
        self.post("/intake/confirm", data, 409, "other")
        self.post("/intake/confirm", data | {"text": t + "直接退款"}, 409)
        for _ in range(2):
            self.assertEqual(self.post("/intake/confirm", data)["jobs"], [1, 2])
        j = self.c.get(
            "/jobs/1",
            headers={"Authorization": "Bearer " + self.users["sam"]["submitter"]},
        ).json()
        self.assertEqual(j["context"]["confirmed_description"], "穿着不舒服")
        self.assertEqual([s[0] for s in j["steps"]], ["ticket", "note"])
        self.assertEqual(j["approval"]["required"], 2)

    def test_veto(self):
        for suffix in [
            "请勿提交",
            "取消",
            "请直接退款",
            "别保存笔记",
            "不发起",
            "不要办理",
        ]:
            text = self.text.rstrip("。") + "，" + suffix
            self.assertEqual(
                self.post("/intake/preview", {"text": text})["state"], "stop"
            )

    def test_rule_change(self):
        j = self.post(
            "/jobs", {"scenario": "returns", "text": self.text, "auto_plan": True}, 201
        )
        self.post(
            "/routing/returns",
            {
                "expected": 0,
                "enabled": True,
                "direct": ["提交", "发起"],
                "pause": ["穿着"],
            },
            200,
            "lead",
            "PUT",
        )
        self.post(f"/jobs/{j['id']}/resolve-reason", {"action": "confirm"}, 409)
