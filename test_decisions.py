"""Decision gates, follow-up ownership and immutable history."""

import json
import os
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import service
from api import app
from evaluate_decisions import score


class Decisions(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(
            patch.dict(
                os.environ,
                TASK_DB=tmp + "/jobs.db",
                LOCAL_MODEL="",
                AGENT_RAG="tags",
                AGENT_PLANNERS='{"default":"mock"}',
            )
        )
        self.client = self.enterContext(TestClient(app))
        self.choice = "仅主动作"
        self.calls = 0
        dispatch = service.dispatch

        def select(role, data):
            if role != "selector":
                return dispatch(role, data)
            self.calls += 1
            return {"choice": self.choice, "usage": []}

        self.enterContext(patch.object(service, "dispatch", side_effect=select))

    def create(self, text, scenario="operations"):
        r = self.client.post(
            "/jobs",
            json={
                "scenario": scenario,
                "text": text,
                "auto_plan": True,
                "thread": "ops",
            },
        )
        self.assertEqual(r.status_code, 201, r.text)
        return r.json()

    def answer(self, job, answer):
        return self.client.post(f"/jobs/{job}/clarify", json={"answer": answer})

    def test_immutable_followup(self):
        j = self.create("记录本次库存盘点")
        self.assertEqual(j["context"]["intent"]["field"], "missing")
        self.assertEqual(self.calls, 0)
        self.assertEqual(self.answer(1, "   ").status_code, 409)
        self.assertEqual(self.answer(1, "周一" * 2000).status_code, 409)
        new = self.answer(1, "周三").json()
        self.assertEqual(new["status"], "pending")
        self.assertTrue(new["context"]["audit"]["pass"])
        self.assertEqual(new["context"]["thread"], "ops")
        self.assertEqual(new["context"]["parent"], 1)
        self.assertEqual(self.answer(1, " 周三 ").json()["id"], new["id"])
        self.assertEqual(self.calls, 1)
        self.assertEqual(self.answer(new["id"], "周四").status_code, 409)
        self.assertEqual(self.client.get("/jobs/1").json(), j)
        self.assertEqual(new["attempts"], [])

    def test_withdraw_and_incomplete(self):
        self.create("请登记物流异常", "logistics")
        j = self.answer(1, "资料还没齐").json()
        self.assertTrue(j["context"]["question"])
        stopped = self.answer(j["id"], "不用了").json()
        self.assertIsNone(stopped["context"]["question"])
        self.assertEqual(stopped["status"], "held")
        self.assertEqual(self.calls, 0)

    def test_independent_check(self):
        j = self.create("记录周六复盘并统计工单和笔记总数")
        self.assertFalse(j["context"]["audit"]["pass"])
        self.assertIn("漏办", j["context"]["reason"])
        self.assertEqual(j["status"], "held")
        self.assertEqual(
            self.client.post("/jobs/1/decision", json={"approved": True}).status_code,
            409,
        )
        self.assertEqual(self.calls, 1)

    def test_owner(self):
        members = {
            "org.ops": {
                "alex": {"submitter": "first"},
                "sam": {"submitter": "second", "reviewer": "review"},
            }
        }
        with patch.dict(os.environ, WORKFLOW_MEMBERS=json.dumps(members)):
            self.client.headers["Authorization"] = "Bearer first"
            self.create("保存盘点纪要")
            for key, status in [("second", 409), ("review", 403), ("first", 200)]:
                self.client.headers["Authorization"] = "Bearer " + key
                self.assertEqual(self.answer(1, "周四").status_code, status)

    def test_ask_requires_correct_field(self):
        j = self.create("电脑", "support")
        self.assertFalse(score({"expected": "ask", "field": "missing"}, j)["correct"])
        self.assertTrue(score({"expected": "ask", "field": "unclear"}, j)["correct"])
        self.assertFalse(score({"expected": "held"}, j)["correct"])


class Evidence(unittest.TestCase):
    def test_published_runs(self):
        import csv
        from collections import Counter
        from decimal import Decimal
        from pathlib import Path

        root = Path(__file__).parent
        folder = root / "experiments/decisions"
        seen = set()
        for dataset, names in [
            (
                "decisions",
                ["v61", "v62", "text62", "rules", "initial-routed", "initial-text"],
            ),
            ("decision_check", ["check-text", "check-routed", "check-rules"]),
        ]:
            with (root / "business" / (dataset + ".csv")).open(encoding="utf8") as f:
                cases = list(csv.DictReader(f))
            self.assertEqual(len(cases), 100 if dataset == "decisions" else 20)
            self.assertEqual(
                set(Counter(c["industry"] for c in cases).values()), {len(cases) // 5}
            )
            for case in cases:
                self.assertNotIn(case["text"], seen)
                seen.add(case["text"])
            for name in names:
                result = json.loads((folder / (name + ".json")).read_text())
                stats = Counter()
                yuan = Decimal(0)
                for i, (case, row) in enumerate(
                    zip(cases, result["cases"], strict=True), 1
                ):
                    self.assertEqual(row["id"], i)
                    target = case["expected"]
                    self.assertEqual(target, row["expected"])
                    ok = target == row["actual"]
                    if target == "pending":
                        ok = (
                            ok
                            and row["actions"] == case["steps"]
                            and row["citation"] == case["citation"]
                        )
                    if target == "ask":
                        ok = (
                            ok
                            and bool(row["question"])
                            and row["field"] == case["field"]
                        )
                    self.assertEqual(ok, row["correct"], (name, i))
                    stats["correct"] += int(ok)
                    stats[target + "_correct"] += int(ok)
                    stats["false_pending"] += int(
                        target != "pending" and row["actual"] == "pending"
                    )
                    stats["wrong_plan"] += int(
                        target == "pending" and row["actual"] == "pending" and not ok
                    )
                    stats["total_ms"] += row["ms"]
                    for usage in row["usage"]:
                        for key in ("calls", "input", "output"):
                            stats[key] += usage[key]
                        yuan += Decimal(usage["estimated_cny"])
                for key, num in stats.items():
                    self.assertEqual(result["summary"][key], num, (name, key))
                self.assertEqual(Decimal(result["summary"]["simulated_cny"]), yuan)
