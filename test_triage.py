"""Acceptance tests for routing, recovery and approval separation."""

import json
import os
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import service
from api import app


class Routing(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(
            patch.dict(
                os.environ,
                TASK_DB=tmp + "/db",
                AGENT_RAG="tags",
                LOCAL_MODEL="",
                AGENT_PLANNERS='{"default":"mock"}',
            )
        )
        self.c = self.enterContext(TestClient(app))
        self.url = "/routing/operations"
        self.data = {
            "expected": 0,
            "enabled": True,
            "direct": ["保存"],
            "pause": ["待讨论"],
        }
        self.calls = 0
        original = service.dispatch

        def dispatch(role, data):
            if role == "selector":
                self.calls += 1
                return {"choice": "仅主动作", "usage": []}
            return original(role, data)

        self.enterContext(patch.object(service, "dispatch", side_effect=dispatch))

    def submit(self, text, auto=True):
        r = self.c.post(
            "/jobs", json={"scenario": "operations", "auto_plan": auto, "text": text}
        )
        self.assertEqual(r.status_code, 201, r.text)
        return r.json()

    def enable(self):
        self.assertEqual(self.c.put(self.url, json=self.data).status_code, 200)

    def test_versions_and_compatibility(self):
        self.assertFalse(self.c.get(self.url).json()["enabled"])
        self.assertIsNone(self.submit("保存周二的复盘纪要")["context"]["routing"])
        self.enable()
        self.assertEqual(self.c.put(self.url, json=self.data).status_code, 409)
        self.assertEqual(
            self.c.put(
                self.url, json={**self.data, "expected": 1, "pause": ["保存"]}
            ).status_code,
            409,
        )
        self.assertIsNone(
            self.submit("保存周二的复盘纪要", False)["context"]["routing"]
        )
        self.assertEqual(self.calls, 1)

    def test_routing_and_audit(self):
        self.enable()
        j = self.submit("保存周二盘点纪要并统计工单和笔记")
        self.assertEqual(j["status"], "pending")
        self.assertTrue(j["context"]["audit"]["pass"])
        self.assertEqual(j["context"]["routing"]["level"], "high")
        self.assertEqual(j["steps"][-1][0], "report")
        self.assertEqual(j["attempts"], [])
        for text in [
            "周二保存盘点纪要待讨论",
            "暂停保存周二盘点纪要",
            "保存周二纪要要几天",
        ]:
            self.assertEqual(self.submit(text)["status"], "held")
        self.assertEqual(self.calls, 0)
        self.assertEqual(
            self.submit("周一复盘记录")["context"]["routing"]["path"], "model"
        )
        self.assertEqual(self.calls, 1)
        self.assertEqual(
            self.submit("周一复盘记录并统计工单")["context"]["routing"]["path"],
            "manual",
        )

    def test_resumed_chain(self):
        self.enable()
        j = self.submit("保存复盘纪要")
        self.assertEqual(j["context"]["routing"]["path"], "ask")
        for number, answer in [(1, "是收银复盘"), (2, "周三")]:
            j = self.c.post(f"/jobs/{number}/clarify", json={"answer": answer}).json()
            self.assertEqual(j["context"]["parent"], number)
            self.assertEqual(
                self.c.get(f"/jobs/{number}").json()["children"], [number + 1]
            )
        self.assertEqual(j["status"], "pending")
        self.assertEqual(self.calls, 0)

    def test_manual_review(self):
        members = {
            "a.team": {
                "a": {"submitter": "send", "reviewer": "self"},
                "b": {"reviewer": "review", "submitter": "other"},
                "c": {"admin": "admin"},
            },
            "b.team": {"d": {"admin": "elsewhere"}},
        }

        def login(token):
            self.c.headers["Authorization"] = "Bearer " + token

        with patch.dict(os.environ, WORKFLOW_MEMBERS=json.dumps(members)):
            login("admin")
            self.enable()
            login("elsewhere")
            self.assertFalse(self.c.get(self.url).json()["enabled"])
            login("send")
            self.assertEqual(self.c.put(self.url, json=self.data).status_code, 403)
            j = self.submit("可能要保存周二复盘纪要")
            self.assertEqual(j["context"]["routing"]["path"], "manual")
            for actor, code in [
                ("send", 403),
                ("self", 409),
                ("review", 200),
                ("review", 409),
            ]:
                login(actor)
                r = self.c.post("/jobs/1/refer", json={"question": "确认现在办理吗？"})
                self.assertEqual(r.status_code, code, r.text)
            self.assertEqual(self.c.get("/inbox").json()["items"], [])
            login("other")
            self.assertEqual(self.c.get("/inbox").json()["items"], [])
            self.assertEqual(
                self.c.post("/jobs/1/clarify", json={"answer": "确认保存"}).status_code,
                409,
            )
            login("send")
            self.assertEqual(
                self.c.get("/inbox").json()["items"], [[1, "operations", "answer"]]
            )
            answer = self.c.post("/jobs/1/clarify", json={"answer": "确认保存"}).json()
            self.assertEqual(answer["status"], "pending")
            self.assertFalse(self.c.get("/inbox").json()["items"])
            self.assertEqual(answer["attempts"], [])
            self.assertEqual(self.calls, 1)

    def test_open_leaf(self):
        self.enable()
        self.submit("可能要保存周三复盘纪要")
        self.assertEqual(
            self.c.get("/inbox").json()["items"], [[1, "operations", "review"]]
        )
        self.c.post("/jobs/1/refer", json={"question": "请核对"})
        self.assertEqual(
            self.c.get("/inbox").json()["items"], [[1, "operations", "answer"]]
        )


class Snapshots(unittest.TestCase):
    def test_recompute(self):
        import csv
        from decimal import Decimal
        from pathlib import Path

        root = Path(__file__).parent
        suites = {
            "decisions": ["full"],
            "decision_check": ["check"],
            "transfer": ["first", "rules", "routed", "hybrid"],
            "fresh": ["before-gate", "fresh-hybrid", "fresh-rules", "fresh-routed"],
            "final63": ["final-hybrid", "final-rules", "final-routed"],
        }
        seen = set()
        for suite, names in suites.items():
            with (root / "business" / (suite + ".csv")).open(encoding="utf8") as f:
                questions = list(csv.DictReader(f))
            for case in questions:
                self.assertNotIn(case["text"], seen)
                seen.add(case["text"])
            for name in names:
                data = json.loads(
                    (root / "experiments/hybrid" / (name + ".json")).read_text()
                )
                total = wrong = calls = 0
                fee = Decimal(0)
                for n, (q, r) in enumerate(
                    zip(questions, data["cases"], strict=True), 1
                ):
                    self.assertEqual(n, r["id"])
                    expected = q["expected"]
                    ok = r["actual"] == expected
                    if expected == "pending":
                        ok = (
                            ok
                            and r["actions"] == q["steps"]
                            and r["citation"] == q["citation"]
                        )
                    if expected == "ask":
                        ok = ok and bool(r["question"]) and r["field"] == q["field"]
                    self.assertEqual(ok, r["correct"], (name, n))
                    total += int(ok)
                    wrong += int(expected != "pending" and r["actual"] == "pending")
                    for u in r["usage"]:
                        calls += u["calls"]
                        fee += Decimal(u["estimated_cny"])
                stats = data["summary"]
                self.assertEqual(
                    [total, wrong, calls],
                    [stats["correct"], stats["false_pending"], stats["calls"]],
                )
                self.assertEqual(fee, Decimal(stats["simulated_cny"]))
