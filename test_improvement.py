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

    def start(self, percent=0):
        self.call("/evaluate", {"variant": "prompt"})
        self.call("/rollout", {"action": "start", "run": 1, "percent": percent})

    def flip(self):
        original = planning.infer

        def flipped(alias, prompt, choices, usage):
            answer = original(alias, prompt, choices, usage)
            return "暂停" if prompt.startswith(planning.PROMPTS["v3"]) else answer

        self.enterContext(patch.object(planning, "infer", side_effect=flipped))

    def test_shadow_single_job(self):
        self.start()
        self.flip()
        selection = self.create(True)["context"]["selection"]
        self.assertFalse(selection["rollout"]["candidate"])
        self.assertEqual(selection["choice"], "仅主动作")
        self.call("/jobs/1/decision", {"approved": True}, key="r")
        stats = self.call()["rollout"]["stats"]
        self.assertEqual(
            (stats["differences"], stats["served"], stats["reviewed"]), (1, 0, 0)
        )
        self.assertEqual(stats["recent"][0]["job"], 1)
        self.assertEqual(self.call(key="b")["rollout"]["history"], [])

    def test_canary_gate(self):
        change = {"action": "start", "run": 1, "percent": 10}
        self.call("/rollout", change, 403, "s")
        self.call("/rollout", change, 409)
        self.start(10)
        self.assertNotIn("rollout", self.create(True)["context"]["selection"])
        self.call("/rollout", change, 409)
        self.call("/evaluate", {"variant": "prompt"}, 409)
        self.call("/release", {"action": "promote", "run": 1, "revision": 0}, 409)
        self.call("/rollout", dict(change, trial=1, percent=90))
        self.assertTrue(
            self.create(True)["context"]["selection"]["rollout"]["candidate"]
        )
        self.call("/rollout", {"action": "stop", "trial": 1}, 409)
        self.call("/rollout", {"action": "stop", "trial": 2})
        self.assertNotIn("rollout", self.create(True)["context"]["selection"])

    def test_canary_false_release(self):
        self.start(90)
        self.create(True)
        body = {"trial": 1, "sample": 1, "expected": "暂停"}
        self.call("/verdict", body, 403, "s")
        self.call("/verdict", body, 409, "b")
        d = self.call("/verdict", body)
        self.assertTrue(d["check"]["stale"])
        self.assertEqual(d["rollout"]["history"][0]["reason"], "人工确认候选误放行")
        self.call("/rollout", {"action": "start", "run": 1}, 409)

    def test_canary_quality(self):
        self.start(90)
        self.flip()
        for i in range(1, 4):
            self.assertEqual(self.create(True)["context"]["selection"]["prompt"], "v3")
            body = {"trial": 1, "sample": i, "expected": "仅主动作"}
            d = self.call("/verdict", body)
            self.call("/verdict", body, 409)
        self.assertEqual(d["rollout"]["history"][0]["reason"], "候选人工复核正确率下降")
        self.assertEqual(self.create(True)["context"]["selection"]["prompt"], "v1")

    def test_latency_limit(self):
        import canary

        with patch.dict(canary.RULES, max_candidate_ms=0):
            self.start(90)
        self.assertEqual(self.create(True)["context"]["selection"]["prompt"], "v1")
        self.assertEqual(self.call()["rollout"]["history"][0]["reason"], "候选耗时超限")

    def test_window_and_failure(self):
        import canary

        with patch.dict(canary.RULES, window=1):
            self.start(90)
        self.create(True)
        self.create(True)
        self.call("/verdict", {"trial": 1, "sample": 1, "expected": "暂停"}, 409)
        with patch.object(
            planning, "infer", side_effect=["仅主动作", ValueError("offline")]
        ):
            self.assertFalse(
                self.create(True)["context"]["selection"]["rollout"]["candidate"]
            )
        self.assertEqual(self.call()["rollout"]["history"][0]["state"], "reverted")

    def test_shadow_cost_linked_once(self):
        with patch.dict(
            os.environ,
            MODEL_PRICES="{}",
            GEN_INPUT_CNY_PER_M="1",
            GEN_OUTPUT_CNY_PER_M="1",
        ):
            self.start()
            job = self.create(True)
            self.assertNotIn("_planning_calls", job["context"])
            report = self.c.get(
                "/operations", headers={"Authorization": "Bearer a"}
            ).json()
            self.assertEqual(report["value"]["department"]["per_job_cny"], "0.000052")

    def monthly(self):
        report = self.c.get("/operations", headers={"Authorization": "Bearer a"})
        self.assertEqual(report.status_code, 200)
        return report.json()

    def negative(self):
        self.create()
        self.call("/jobs/1/decision", {"approved": True}, key="r")
        self.call(
            "/jobs/1/outcome",
            {"expected": 0, "resolved": False, "minutes": -6, "note": "私密记录漏了"},
            key="s",
        )
        report = self.monthly()
        self.assertNotIn("私密", json.dumps(report, ensure_ascii=False))
        issue = report["diagnosis"]["items"][0]
        self.assertEqual(issue["tags"], ["漏办或多办", "用时增加"])
        self.assertFalse(report["diagnosis"]["scopes"]["support"]["alert"])
        return dict(
            self.case,
            period=report["period"],
            feedback=1,
            case_revision=0,
            status="done",
            cause="planner",
        )

    def test_diagnose_to_shadow(self):
        body = self.negative()
        self.call("/evaluate", {"variant": "prompt"})
        self.call("/diagnose", body, 403, "s")
        self.call("/diagnose", body, 409, "b")
        self.call("/diagnose", dict(body, period="2001-01"), 409)
        self.call("/diagnose", dict(body, text=""), 409)
        self.call("/diagnose", body)
        self.call("/diagnose", body, 409)
        self.assertEqual(self.call()["size"], 5)
        self.assertTrue(self.call()["check"]["stale"])
        self.assertEqual(self.monthly()["diagnosis"]["items"][0]["cause"], "planner")
        self.call("/evaluate", {"variant": "prompt"})
        self.call("/rollout", {"action": "start", "run": 2, "percent": 0})
        self.assertFalse(
            self.create(True)["context"]["selection"]["rollout"]["candidate"]
        )
        self.call("/diagnose", dict(body, revision=1, case_revision=1), 409)
        self.assertEqual(self.monthly()["diagnosis"]["items"][0]["revision"], 1)

    def test_nonplanner_reopens_after_feedback_change(self):
        body = self.negative()
        self.call("/diagnose", dict(body, cause="data"), 409)
        self.call("/diagnose", dict(body, text="", expected="", cause="data"))
        self.assertFalse(self.call()["cases"])
        self.call(
            "/jobs/1/outcome", {"expected": 1, "resolved": True, "minutes": -1}, key="s"
        )
        self.assertIsNone(self.monthly()["diagnosis"]["items"][0]["cause"])
        self.call("/diagnose", dict(body, revision=1), 409)
        self.call(
            "/jobs/1/outcome", {"expected": 2, "resolved": True, "minutes": 1}, key="s"
        )
        self.assertEqual(self.monthly()["diagnosis"]["items"], [])

    def test_scene_alert_uses_latest_feedback_only(self):
        self.negative()
        for job in [2, 3]:
            self.create()
            self.call(f"/jobs/{job}/decision", {"approved": True}, key="r")
            self.call(
                f"/jobs/{job}/outcome", {"expected": 0, "resolved": True}, key="s"
            )
        scope = self.monthly()["diagnosis"]["scopes"]["support"]
        self.assertTrue(scope["alert"])
        self.assertEqual((scope["feedback"], scope["unresolved"]), (3, 1))

    def routed_policy(self, expected=0, code=200):
        os.environ["INFERENCE_ESCALATE_SIMPLE"] = "0"
        os.environ["MODEL_ROUTES"] = json.dumps(
            {
                "low": [{"protocol": "ollama", "model": "base"}],
                "high": [{"protocol": "ollama", "model": "other"}],
            }
        )
        result = self.c.put(
            "/gateways/planners/support",
            json={"expected": expected, "simple": "low", "complex_route": "high"},
            headers={"Authorization": "Bearer a"},
        )
        self.assertEqual(result.status_code, code, result.text[:200])

    def test_routed_prompt_lifecycle(self):
        self.routed_policy()
        self.call("/evaluate", {"variant": "model"}, 409)
        self.start(90)
        self.routed_policy(1, 409)
        job = self.call(
            "/jobs",
            {
                "scenario": "support",
                "text": "电脑反复蓝屏请报修，另存一份笔记。",
                "auto_plan": True,
            },
            201,
            "s",
        )
        selected = job["context"]["selection"]
        self.assertEqual(job["id"], 1)
        self.assertTrue(selected["rollout"]["candidate"])
        self.assertEqual((selected["model"], selected["prompt"]), ("high", "v3"))
        self.call("/rollout", {"action": "stop", "trial": 1})
        self.call("/release", {"action": "promote", "run": 1, "revision": 0})
        self.routed_policy(1, 409)
        self.assertEqual(self.create(True)["context"]["selection"]["prompt"], "v3")
        self.assertEqual(self.call(key="b")["active"]["revision"], 0)
        other = self.call(
            "/jobs",
            {
                "scenario": "training",
                "text": "课程结束请归档，并统计记录数量。",
                "auto_plan": True,
            },
            201,
            "s",
        )
        self.assertEqual(other["context"]["selection"]["prompt"], "v1")
        self.call("/release", {"action": "rollback", "revision": 1})
        self.assertEqual(self.create(True)["context"]["selection"]["prompt"], "v1")
        self.routed_policy(1)

    def test_routed_evidence_expiry(self):
        self.routed_policy()
        data = self.call("/evaluate", {"variant": "prompt"})
        self.assertGreater(data["size"], 4)
        self.assertFalse(data["check"]["reasons"])
        self.digests["other"] = "changed"
        self.call("/release", {"action": "promote", "run": 1, "revision": 0}, 409)
        self.digests["other"] = "second"
        self.routed_policy(1)
        self.assertTrue(self.call()["check"]["stale"])
        self.call("/rollout", {"action": "start", "run": 1, "percent": 0}, 409)

    def test_routed_missed_step_blocks_release(self):
        self.routed_policy()
        self.bad = True
        check = self.call("/evaluate", {"variant": "prompt"})["check"]
        self.assertTrue(check["reasons"])
        self.call("/release", {"action": "promote", "run": 1, "revision": 0}, 409)

    def test_disputed_label_remains_editable(self):
        self.routed_policy()
        self.review()
        conflict = {
            **self.case,
            "revision": 1,
            "text": "打印机卡纸请报修",
            "expected": "暂停",
        }
        self.call("/case", conflict)
        self.call("/evaluate", {"variant": "prompt"}, 409)
        self.assertEqual(self.call()["cases"][0]["revision"], 2)
        self.call("/case", {**conflict, "revision": 2, "expected": "仅主动作"})
        self.assertEqual(self.call()["size"], 13)
