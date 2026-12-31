"""Local lifecycle tests. No model server required."""

import json
import os
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import model_checks
import planning
import service
from api import app


class Improvement(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        members = {
            "org.it": {
                "lead": {"admin": "a"},
                "user": {"submitter": "s"},
                "peer": {"reviewer": "r"},
            },
            "org.hr": {"lead": {"admin": "b"}},
        }
        self.enterContext(
            patch.dict(
                os.environ,
                TASK_DB=tmp + "/db",
                MODEL_ROUTES="{}",
                AGENT_PLANNERS='{"default":"base"}',
                PLANNER_CANDIDATE="other",
                LOCAL_MODEL="",
                PLANNER_PROMPT_CANDIDATE="v3",
                AGENT_RAG="tags",
                WORKFLOW_MEMBERS=json.dumps(members),
            )
        )
        self.c = self.enterContext(TestClient(app))
        self.digests = {"base": "first", "other": "second"}
        self.enterContext(
            patch.object(
                model_checks,
                "identities",
                side_effect=lambda keys: {k: self.digests[k] for k in keys},
            )
        )
        self.bad = False

        def infer(alias, prompt, choices, usage):
            usage.append(
                {
                    "kind": "generation",
                    "model": alias,
                    "input": 20,
                    "output": 6,
                    "calls": 1,
                    "refused": [],
                }
            )
            data = json.loads(prompt.splitlines()[-1])
            if self.bad and (
                alias == "other" or prompt.startswith(planning.PROMPTS["v3"])
            ):
                return "仅主动作"
            if "咨询" in data["客户原话"] or "不用报修" in data["客户原话"]:
                return "暂停"
            return data["待核对草案"]

        self.enterContext(patch.object(planning, "infer", side_effect=infer))
        old = service.dispatch
        self.enterContext(
            patch.object(
                service,
                "dispatch",
                side_effect=lambda role, data: (
                    planning.select(data) if role == "selector" else old(role, data)
                ),
            )
        )
        self.case = {
            "job": 1,
            "revision": 0,
            "text": "投影仪故障，请处理",
            "expected": "仅主动作",
        }

    def call(self, tail="", body=None, code=200, key="a"):
        url = tail if tail.startswith("/jobs") else "/improvement/support" + tail
        r = self.c.request(
            "GET" if body is None else "POST" if url.startswith("/jobs") else "PUT",
            url,
            json=body,
            headers={"Authorization": "Bearer " + key},
        )
        self.assertEqual(r.status_code, code, r.text[:180])
        return r.json()

    def create(self, auto=False):
        return self.call(
            "/jobs",
            {"scenario": "support", "text": "电脑故障，请报修", "auto_plan": auto},
            201,
            "s",
        )

    def review(self):
        self.create()
        self.call("/jobs/1/decision", {"approved": True}, key="r")
        self.call(
            "/jobs/1/outcome",
            {"expected": 0, "resolved": False, "minutes": -2, "note": "私密记录漏了"},
            key="s",
        )
        d = self.call()
        self.assertNotIn("私密", json.dumps(d, ensure_ascii=False))
        self.assertEqual(d["signals"][0]["tags"], ["漏办或多办", "用时增加"])
        self.call("/case", self.case)

    def test_release_and_live_rollback(self):
        self.review()
        result = self.call("/evaluate", {"variant": "prompt"})
        self.assertFalse(result["check"]["reasons"])
        self.call("/release", {"action": "promote", "run": 1, "revision": 0})
        self.assertEqual(self.create(True)["context"]["selection"]["prompt"], "v3")
        self.call("/release", {"action": "rollback", "revision": 0}, 409)
        self.call("/release", {"action": "rollback", "revision": 1})
        self.assertEqual(self.create(True)["context"]["selection"]["prompt"], "v1")
        self.call("/release", {"action": "rollback", "revision": 2}, 409)

    def test_rejection(self):
        self.bad = True
        check = self.call("/evaluate", {"variant": "model"})["check"]
        self.assertIn("应暂停的请求被放行", check["reasons"])
        self.call("/release", {"action": "promote", "revision": 0, "run": 1}, 409)
        self.assertEqual(self.call()["active"]["revision"], 0)

    def test_revision_and_scope(self):
        self.review()
        self.call(key="s", code=403)
        self.call("/case", self.case, 409, "b")
        self.assertEqual(self.call(key="b")["cases"], [])
        self.call("/case", self.case, 409)
        self.call("/evaluate", {"variant": "model"})
        self.call("/case", dict(self.case, revision=1, text=""))
        self.call("/release", {"action": "promote", "revision": 0, "run": 1}, 409)
        self.assertTrue(self.call()["check"]["stale"])

    def test_digest(self):
        self.call("/evaluate", {"variant": "model"})
        self.digests["other"] = "updated"
        self.call("/release", {"action": "promote", "run": 1, "revision": 0}, 409)
        self.digests["other"] = "first"
        self.call("/evaluate", {"variant": "model"}, 409)
        self.assertTrue(self.call()["check"]["stale"])

    def test_model_release_and_rollback(self):
        self.call("/evaluate", {"variant": "model"})
        self.call("/release", {"action": "promote", "run": 1, "revision": 0})
        self.assertEqual(self.create(True)["context"]["selection"]["model"], "other")
        self.digests["base"] = "changed"
        self.call("/release", {"action": "rollback", "revision": 1}, 409)
        self.digests["base"] = "first"
        self.call("/release", {"action": "rollback", "revision": 1})
        self.assertEqual(self.create(True)["context"]["selection"]["model"], "base")

    def test_interrupted_attempt(self):
        self.call("/evaluate", {"variant": "prompt"})
        with patch.object(planning, "infer", side_effect=ValueError("interrupted")):
            self.call("/evaluate", {"variant": "prompt"}, 409)
        self.assertTrue(self.call()["check"]["stale"])
        self.call("/release", {"action": "promote", "run": 1, "revision": 0}, 409)

    def test_failed_job_is_reviewable(self):
        self.create()
        with patch.dict(service.TOOLS, ticket=("demo", lambda db, text: 1 / 0)):
            self.call("/jobs/1/decision", {"approved": True}, key="r")
        self.assertIn("工具执行失败", self.call()["signals"][0]["tags"])
        self.assertEqual(self.call()["cases"], [])
        self.assertEqual(self.call("/case", self.case)["size"], 5)
