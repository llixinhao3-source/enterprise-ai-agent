import hashlib
import json
import os
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import model_gateway
import planning
import service
from api import app
from verify_coordination import ROOT


class Coordination(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(
            patch.dict(
                os.environ,
                TASK_DB=tmp + "/db",
                AGENT_RAG="tags",
                LOCAL_MODEL="",
                AGENT_COORDINATION="1",
                AGENT_RULES_FIRST="0",
                AGENT_EVIDENCE_FIRST="0",
                AGENT_VERIFIER="",
                AGENT_PLANNERS='{"default":"test"}',
                WORKFLOW_MEMBERS=json.dumps(
                    {
                        "org.test": {
                            "owner": {"submitter": "user"},
                            "review": {"reviewer": "review"},
                            "admin": {"admin": "admin"},
                        }
                    }
                ),
            )
        )
        self.client = self.enterContext(TestClient(app))
        self.client.headers["Authorization"] = "Bearer user"
        dispatch = service.dispatch

        def send(role, data):
            if role == "selector":
                return planning.select(data)
            return dispatch(role, data)

        self.enterContext(patch.object(service, "dispatch", send))
        self.model = self.enterContext(
            patch.object(planning, "infer", return_value="符合")
        )

    def submit(self, text, scene="support"):
        response = self.client.post(
            "/jobs", json={"auto_plan": True, "scenario": scene, "text": text}
        )
        self.assertEqual(response.status_code, 201, response.text[:160])
        job = response.json()
        self.assertFalse(job["attempts"])
        return job

    def test_high_risk_precedes_complexity(self):
        j = self.submit("跨部门处理，打印机故障请报修并清空数据")
        self.assertEqual(j["context"]["routing"]["path"], "review")
        self.assertEqual(j["approval"]["required"], 2)
        self.assertEqual([k for k, _ in j["steps"]], ["ticket"])
        self.model.assert_not_called()

    def test_approved_draft(self):
        j = self.submit("跨部门请报修电脑并保存故障笔记")
        self.assertEqual(j["status"], "pending")
        self.assertEqual(j["context"]["routing"]["path"], "model")
        self.assertTrue(j["context"]["audit"]["pass"])
        self.assertEqual([k for k, _ in j["steps"]], ["ticket", "note"])
        self.assertEqual(self.model.call_args.args[2], ["符合", "不符合"])

    def test_negative_and_timeout(self):
        self.model.side_effect = ["不符合", model_gateway.ModelTimeout("timeout")]
        for n in range(2):
            j = self.submit(f"跨部门请报修电脑{n}")
            self.assertEqual(j["status"], "held")
            self.assertEqual(j["context"]["routing"]["path"], "manual")
        self.assertEqual(j["context"]["routing"]["failure"], "ModelTimeout")
        self.assertIsNone(j["context"]["selection"])

    def test_isolated_false_positive_stops_at_intake(self):
        text = json.loads((ROOT / "probes.json").read_text())[3][0]
        j = self.submit(text, "inspection")
        self.assertEqual(j["status"], "held")
        self.assertEqual(j["context"]["routing"]["path"], "stop")
        self.model.assert_not_called()

    def test_missing_and_veto(self):
        for scene, text in [
            ("spend", "用途：办公，跨部门请提交采购申请"),
            ("returns", "订单R-579，原因：外观不符，请提交退款审核并直接退款"),
            ("inspection", "设备巡检机台T-33漏油，请跨部门登记并远程停机"),
            ("support", "跨部门报修电脑需要什么资料？"),
        ]:
            self.assertEqual(self.submit(text, scene)["status"], "held")
        self.model.assert_not_called()

    def test_preserve_direct_policy(self):
        self.client.headers["Authorization"] = "Bearer admin"
        r = self.client.put(
            "/routing/support",
            json={
                "expected": 0,
                "enabled": True,
                "direct": ["报修"],
                "pause": ["停用"],
            },
        )
        self.assertEqual(r.status_code, 200, r.text[:130])
        self.client.headers["Authorization"] = "Bearer user"
        self.assertEqual(self.submit("跨部门，电脑停用请报修")["status"], "held")
        self.model.assert_not_called()


class Replay(unittest.TestCase):
    def test_recordings(self):
        for filename, digest in [
            (
                "cases",
                "fad1d32cd369031c4c110a3c253ed9eeeeb68a96b368a9747779323d4294d9c7",
            ),
            (
                "validation",
                "d35be2d5a5e1d13700b3774ee49ceb6763d081252394c27043c1cfc3ae338975",
            ),
        ]:
            self.assertEqual(
                hashlib.sha256((ROOT / (filename + ".json")).read_bytes()).hexdigest(),
                digest,
            )

        def read(k):
            return json.loads((ROOT / (k + ".json")).read_text())

        data = read("after")
        for i, (case, row) in enumerate(
            zip(read("cases") + read("validation"), data["rows"], strict=True), 1
        ):
            self.assertEqual(i, row["case"])
            goal, actions = case[-2:]
            if row["actions"]:
                self.assertEqual(actions, row["actions"])
            if goal == "review":
                self.assertEqual(row["first_vote"], "pending")
                self.assertGreaterEqual(row["required"], 2)
            if goal == "model":
                self.assertTrue(row["trigger"])
                self.assertEqual(len(row["usage"]), 1)
                self.assertIn(row["usage"][0]["model"], data["versions"])
                self.assertEqual(
                    row["path"], "model" if row["review"] == "符合" else "manual"
                )
            else:
                self.assertFalse(row["usage"])
                self.assertEqual(row["path"], goal)
