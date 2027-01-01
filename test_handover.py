import json
import os
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import handover
import runtime
from api import app


class Handover(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(tempfile.TemporaryDirectory())
        self.path = temp + "/tasks"
        members = {
            "org.ops": {
                "lead": {"admin": "a"},
                "sam": {"submitter": "s", "reviewer": "self"},
                "bob": {"reviewer": "r"},
                "amy": {"reviewer": "q"},
            },
            "org.hr": {"lead": {"admin": "b"}},
        }
        self.enterContext(
            patch.dict(
                os.environ,
                TASK_DB=self.path,
                WORKFLOW_MEMBERS=json.dumps(members),
                LOCAL_MODEL="",
                AGENT_RAG="tags",
            )
        )
        self.client = self.enterContext(TestClient(app))
        self.config = {
            "scene": "support",
            "extra": ["note"],
            "expected": 0,
            "approvals": 2,
            "samples": 2,
            "target": 80,
            "action": "save",
        }

    def call(self, body=None, key="a", code=200, path="/solution-delivery"):
        method = (
            "GET" if body is None else "PUT" if path == "/solution-delivery" else "POST"
        )
        res = self.client.request(
            method, path, json=body, headers={"Authorization": "Bearer " + key}
        )
        self.assertEqual(res.status_code, code, res.text[:220])
        return res.json()

    def submit(self, scene, text, revision=1, code=201):
        return self.call(
            {"scenario": scene, "text": text, "revision": revision}, "s", code, "/jobs"
        )

    def approve(self, job, key="r", code=200):
        return self.call({"approved": True}, key, code, f"/jobs/{job}/decision")

    def test_four_templates(self):
        for scene, template in handover.TEMPLATES.items():
            config = dict(self.config, scene=scene, extra=list(template["extras"]))
            report = self.call(dict(config, action="check"))
            self.assertFalse(report["blockers"])
            self.assertEqual(self.call()[scene]["expected"], 0)
            self.call(config)
            self.assertEqual(self.submit(scene, template["stop"])["status"], "held")
            job = self.submit(
                scene, template["request"] + "".join(template["extras"].values())
            )
            self.assertEqual(job["status"], "pending")
            self.assertEqual([s[0] for s in job["steps"]][1:], config["extra"])
            self.assertEqual(self.approve(job["id"])["status"], "pending")
            self.assertEqual(self.approve(job["id"], "q")["status"], "done")
            result = self.call()[scene]["history"][0]
            self.assertEqual(
                (result["total"], result["done"], result["state"]), (2, 1, "未达标")
            )

    def test_immutable_votes_and_restore(self):
        self.call(self.config)
        self.call(self.config, code=409)
        self.call(dict(self.config, expected=1, approvals=1))
        first = self.submit("support", "电脑故障，请报修")
        self.assertEqual(len(first["steps"]), 1)
        self.assertEqual(first["approval"]["required"], 2)
        self.approve(1, "self", 409)
        self.approve(1)
        self.approve(1, "r", 409)
        self.assertEqual(self.approve(1, "q")["status"], "done")
        self.call({"expected": 2, "restore": 1}, path="/versions/support")
        self.assertEqual(
            self.submit("support", "电脑故障，请报修", 3)["approval"]["required"], 2
        )
        self.assertEqual(self.call()["support"]["history"][-1]["state"], "样本不足")

    def test_permissions_and_limits(self):
        self.call(key="s", code=403)
        self.call(self.config, "r", 403)
        for overrides in [
            {"approvals": 3},
            {"extra": ["report"]},
            {"extra": ["note", "note"]},
            {"approvals": 1, "scene": "logistics"},
            {"scene": "unknown"},
        ]:
            self.call(dict(self.config, **overrides), code=409)
        self.call(dict(self.config, target=0), code=422)
        self.call(self.config)
        self.assertEqual(self.call(key="b")["support"]["history"], [])
        with runtime.connect(self.path + ".org.ops.db") as db:
            db.execute("INSERT INTO disabled VALUES('note')")
        self.submit("support", "电脑故障，请报修", code=409)
        check = self.call(dict(self.config, expected=1, action="check"))
        self.assertTrue(check["blockers"])
        self.call(dict(self.config, expected=1), code=409)

    def test_unconfigured_action_holds_and_measurement(self):
        self.call(dict(self.config, extra=[], samples=1))
        self.assertEqual(
            self.submit("support", "电脑故障，请报修并另存沟通笔记。")["status"], "held"
        )
        self.call(dict(self.config, expected=1, samples=1))
        job = self.submit("support", "电脑故障，请报修", 2)
        self.approve(job["id"])
        self.approve(job["id"], "q")
        self.assertEqual(self.call()["support"]["history"][0]["state"], "达标")
