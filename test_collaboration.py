import json
import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import collaboration_check
import model_gateway
import service
import workspace
from api import app
from verify_reliability import SPACES, isolated


class Collaboration(unittest.TestCase):
    def setUp(self):
        members = self.enterContext(isolated())
        self.addCleanup(workspace.scope.reset, workspace.scope.set(SPACES[0]))
        os.environ.update(
            AGENT_PLANNERS='{"default":"primary"}', AGENT_VERIFIER="second"
        )
        self.client = self.enterContext(TestClient(app))
        self.client.headers["Authorization"] = (
            "Bearer " + members[SPACES[0]]["sam"]["submitter"]
        )
        self.reviewer = {
            "Authorization": "Bearer " + members[SPACES[0]]["amy"]["reviewer"]
        }
        self.lead = {"Authorization": "Bearer " + members[SPACES[0]]["lead"]["admin"]}
        self.roles = []
        self.verdict = "一致"
        self.plan = "仅主动作"
        dispatch = service.dispatch

        def fake(role, data):
            self.roles.append(role)
            if role not in ("selector", "verifier"):
                return dispatch(role, data)
            usage = [
                {
                    "kind": "generation",
                    "input": 10,
                    "output": 1,
                    "model": data["model"],
                    "calls": 1,
                }
            ]
            if role == "selector":
                return {"choice": self.plan, "usage": usage}
            self.assertNotIn("memory", data)
            if self.verdict == "deadline":
                raise model_gateway.ModelTimeout("模型超时")
            if self.verdict == "timeout":
                raise model_gateway.ModelError("模型超时")
            return {"decision": self.verdict, "usage": usage}

        self.enterContext(patch.object(service, "dispatch", side_effect=fake))

    def submit(self, text="打印机卡纸请报修", code=201):
        r = self.client.post(
            "/jobs", json={"scenario": "support", "text": text, "auto_plan": True}
        )
        self.assertEqual(r.status_code, code, r.text[:200])
        return r.json()

    def test_preflight(self):
        with self.assertRaises(ValueError):
            collaboration_check.preflight(lambda names: {n: "same" for n in names})
        report = collaboration_check.preflight(lambda names: {n: n for n in names})
        self.assertIn("support", report["scenes"])
        os.environ["MODEL_ROUTES"] = json.dumps(
            {"second": [{"model": "primary", "protocol": "ollama"}]}
        )
        with self.assertRaises(ValueError):
            collaboration_check.preflight(lambda _: {})

    def test_verified_not_approved(self):
        j = self.submit()
        self.assertEqual(j["status"], "pending")
        self.assertEqual(j["attempts"], [])
        self.assertEqual(len(j["context"]["usage"]), 2)
        self.assertEqual(self.roles[-3:], ["selector", "auditor", "verifier"])
        r = self.client.get(f"/jobs/{j['id']}/trace").json()
        self.assertEqual(r["trace"]["stages"][-1]["stage"], "verifier")
        self.assertFalse(r["receipts"])

    def test_veto(self):
        for self.verdict in ["遗漏", "多办", "意图不明"]:
            j = self.submit()
            self.assertEqual(j["status"], "held")
            self.assertFalse(j["context"]["verification"]["passed"])
            self.assertFalse(j["attempts"])

    def test_no_override(self):
        for text in ["打印机卡纸请报修，另存笔记", "打印机卡纸怎么处理？"]:
            self.assertEqual(self.submit(text)["status"], "held")
        self.assertNotIn("verifier", self.roles)

    def test_unavailable_or_identical(self):
        for self.verdict in ["timeout", "未知"]:
            self.submit(code=409)
        os.environ["AGENT_VERIFIER"] = "primary"
        self.submit(code=409)
        self.assertFalse(self.client.get("/overview").json()["recent"])

    def test_opt_in(self):
        os.environ["AGENT_VERIFIER"] = ""
        self.assertNotIn("verification", self.submit()["context"])
        self.assertNotIn("verifier", self.roles)

    def test_reviewer_permission_required(self):
        members = json.loads(os.environ["WORKFLOW_MEMBERS"])
        r = self.client.put(
            "/resources/sam",
            headers={"Authorization": "Bearer " + members[SPACES[0]]["lead"]["admin"]},
            json={"expected": 0, "cap": None, "stages": ["selector"], "routes": {}},
        )
        self.assertEqual(r.status_code, 200)
        self.submit(code=429)
        self.assertNotIn("verifier", self.roles)
        self.assertFalse(self.client.get("/overview").json()["recent"])

    def test_selective_skips_only_simple(self):
        os.environ["AGENT_VERIFIER_MODE"] = "selective"
        j = self.submit()
        self.assertEqual(j["status"], "pending")
        self.assertEqual(j["context"]["schedule"], {"reasons": [], "state": "skipped"})
        self.assertNotIn("verifier", self.roles)
        j = self.submit("打印机反复卡纸请报修")
        self.assertEqual(j["context"]["schedule"]["state"], "verified")
        self.assertIn("场景关注词", j["context"]["schedule"]["reasons"])
        self.assertEqual(j["attempts"], [])
        self.verdict = "遗漏"
        self.plan = "主动作并另外保存一份维修沟通笔记"
        j = self.submit("打印机卡纸请报修，另存笔记")
        self.assertEqual(
            j["context"]["schedule"], {"state": "veto", "reasons": ["多步骤"]}
        )
        self.assertEqual(j["status"], "held")

    def test_selective_timeout_cooldown_and_recovery(self):
        os.environ.update(
            AGENT_VERIFIER_MODE="selective",
            INFERENCE_FAILURE_THRESHOLD="1",
            INFERENCE_COOLDOWN_SECONDS="60",
        )
        text = "打印机反复卡纸请报修"
        self.verdict = "deadline"
        for expected in ["timeout", "blocked"]:
            j = self.submit(text)
            self.assertEqual(j["context"]["schedule"]["state"], expected)
            self.assertEqual(j["context"]["routing"]["path"], "manual")
            self.assertEqual(j["status"], "held")
            self.assertFalse(j["attempts"])
            self.assertEqual(
                self.client.post(
                    f"/jobs/{j['id']}/decision",
                    json={"approved": True},
                    headers=self.reviewer,
                ).status_code,
                409,
            )
        self.assertEqual(self.roles.count("verifier"), 1)
        self.assertIn(
            [j["id"], "support", "review"],
            self.client.get("/inbox", headers=self.reviewer).json()["items"],
        )
        self.assertEqual(self.submit()["status"], "pending")
        with service.database() as db, db:
            db.execute("UPDATE route_health SET resume=1 WHERE stage='verifier'")
        self.verdict = "一致"
        self.assertEqual(self.submit(text)["context"]["schedule"]["state"], "verified")
        self.assertEqual(self.roles.count("verifier"), 2)

    def test_selective_capacity_and_permissions(self):
        os.environ.update(AGENT_VERIFIER_MODE="selective", MODEL_CONCURRENCY="2")
        with service.model_gateway.admission(service.database, "verifier"):
            j = self.submit("打印机反复卡纸请报修")
            self.assertEqual(j["status"], "held")
            self.assertEqual(j["context"]["schedule"]["state"], "busy")
            self.assertNotIn("verifier", self.roles)
        self.assertEqual(self.submit("打印机反复卡纸请报修")["status"], "pending")
        r = self.client.put(
            "/resources/sam",
            headers=self.lead,
            json={"expected": 0, "cap": None, "stages": ["selector"], "routes": {}},
        )
        self.assertEqual(r.status_code, 200)
        self.submit("打印机反复卡纸请报修", code=429)

    def test_selective_invalid_config(self):
        for key, value in [
            ("AGENT_VERIFIER_MODE", "typo"),
            ("AGENT_VERIFIER", ""),
            ("VERIFIER_TIMEOUT_SECONDS", "-1"),
        ]:
            with patch.dict(
                os.environ, {"AGENT_VERIFIER_MODE": "selective", key: value}
            ):
                self.submit(code=409)
        self.assertFalse(self.roles)

    def test_selective_limits(self):
        import scheduling

        self.assertIn(
            "多人审批", scheduling.reasons("logistics", "运单延误", ["shipment"], None)
        )
        self.assertIn(
            "补充对话", scheduling.reasons("support", "", ["ticket"], {"answer": "是"})
        )
        with patch.dict(
            os.environ, VERIFIER_TIMEOUT_SECONDS="15", INFERENCE_TIMEOUT_SECONDS="5"
        ):
            self.assertEqual(scheduling.seconds(), 5)

    def test_shared_verifier_slot(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier

        os.environ.update(AGENT_VERIFIER_MODE="selective", MODEL_CONCURRENCY="4")
        start = Barrier(6)
        entered = Barrier(6)

        def attempt(_):
            workspace.scope.set(SPACES[0])
            start.wait(timeout=10)
            try:
                with model_gateway.admission(service.database, "verifier"):
                    entered.wait(timeout=10)
                    return True
            except model_gateway.Busy:
                entered.wait(timeout=10)
                return False

        with ThreadPoolExecutor(max_workers=6) as pool:
            self.assertEqual(sum(pool.map(attempt, range(6))), 1)
        with (
            model_gateway.admission(service.database, "verifier"),
            model_gateway.admission(service.database, "selector"),
        ):
            token = workspace.scope.set(SPACES[1])
            try:
                with model_gateway.admission(service.database, "verifier"):
                    pass
            finally:
                workspace.scope.reset(token)
        with service.database() as db:
            self.assertEqual(
                db.execute("SELECT count(*) FROM model_slots").fetchone()[0], 0
            )
