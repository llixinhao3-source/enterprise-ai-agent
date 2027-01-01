import hashlib
import json
import os
import unittest

import decisions
import service
import test_decisions
from verify_challenge import assess, cases
from verify_intent11 import ROOT, SUITES


class IntentEvidence(unittest.TestCase):
    create = test_decisions.Decisions.create
    answer = test_decisions.Decisions.answer

    def setUp(self):
        test_decisions.Decisions.setUp(self)
        os.environ.update(
            AGENT_EVIDENCE_FIRST="1", AGENT_VERIFIER="", AGENT_RULES_FIRST="0"
        )

    def test_ask_then_submit(self):
        first = self.create("请保存会议纪要")
        self.assertIn("周", first["context"]["question"])
        self.assertEqual(first["status"], "held")
        updated = self.answer(first["id"], "周五").json()
        self.assertEqual(updated["status"], "pending")
        self.assertEqual(updated["context"]["parent"], first["id"])
        self.assertFalse(updated["attempts"])
        self.assertEqual(self.calls, 0)

    def test_conflict_and_declined_extra(self):
        for text in [
            "周一盘点请保存，统计数量，但不用统计数量",
            "周一盘点请保存，数量另议",
        ]:
            j = self.create(text)
            self.assertEqual(j["status"], "held")
            self.assertTrue(j["context"]["question"])
        j = self.create("周一盘点请保存，不用统计数量")
        self.assertEqual(j["status"], "pending")
        self.assertEqual([k for k, _ in j["steps"]], ["note"])
        self.assertIn("report", j["context"]["intent"]["excluded"])
        self.assertEqual(self.calls, 0)

    def test_correction_requires_owner_decision(self):
        job = self.create("电脑不是不用报修，请现在报修", "support")
        self.assertEqual(job["status"], "held")
        self.assertEqual(job["context"]["intent"]["field"], "correction")
        self.assertEqual(self.answer(job["id"], "好的").status_code, 409)
        self.assertEqual(self.answer(job["id"], "取消办理").json()["status"], "held")
        self.assertEqual(self.answer(job["id"], "确认办理").status_code, 409)
        self.assertEqual(self.calls, 0)

    def test_explicit_department_policy_wins(self):
        r = self.client.put(
            "/routing/operations",
            json={"enabled": False, "expected": 0, "direct": [], "pause": []},
        )
        self.assertEqual(r.status_code, 200, r.text)
        self.create("周三会议纪要请保存")
        self.assertEqual(self.calls, 1)

    def test_veto_and_default(self):
        for text in [
            "周四会议纪要请保存，作废",
            "周四会议纪要请保存并发邮件",
            "如果通过就请保存周四复盘记录",
            "请解释周四复盘记录保存流程",
        ]:
            self.assertEqual(self.create(text)["status"], "held")
        self.assertEqual(self.calls, 0)
        os.environ["AGENT_EVIDENCE_FIRST"] = "0"
        self.create("请保存周四会议纪要")
        self.assertEqual(self.calls, 1)

    def test_audit_rejects_invention_or_omission(self):
        for text, actions in [
            ("运单延误请登记，不用开工单", ["shipment", "ticket"]),
            ("运单延误请登记并建工单", ["shipment"]),
        ]:
            data = {
                "policy": service.SCENARIOS["logistics"],
                "scenario": "logistics",
                "text": text,
                "actions": actions,
                "grounded": True,
            }
            self.assertFalse(decisions.audit(data)["pass"])


class Replay(unittest.TestCase):
    def test_evidence(self):
        raw = (ROOT / SUITES["unseen"]).read_bytes()
        self.assertEqual(
            hashlib.sha256(raw).hexdigest(),
            "28794d436bbf40fb2e4fd4e8de78a46db03c2157332f1c960e7d93a8936627c5",
        )
        old = json.loads((ROOT / "selection/cases.json").read_text())
        new = json.loads(raw)
        self.assertFalse({t for _, t, _ in old} & {t for _, t, _ in new})
        baseline = json.loads((ROOT / "intent11/before.json").read_text())
        for idx, (row, (s, _, goal)) in enumerate(
            zip(baseline["rows"], new, strict=True), 1
        ):
            self.assertEqual(
                (row["case"], row["scene"], row["expected"], row["correct"]),
                (idx, s, goal, row["actual"] == goal),
            )
            self.assertNotIn("error", row)
        results = json.loads((ROOT / "intent11/results.json").read_text())
        for suite, path in SUITES.items():
            good = total = 0
            for row, (s, t, e) in zip(
                results[suite], json.loads((ROOT / path).read_text()), strict=True
            ):
                intent = decisions.grounded(
                    s, decisions.grounded_policy(s, service.SCENARIOS[s]), t
                )
                self.assertEqual(intent, row["intent"])
                self.assertEqual(e == row["actual"], row["correct"])
                if e:
                    total += 1
                    good += row["correct"]
                else:
                    self.assertIsNone(row["actual"])
            self.assertGreaterEqual(good / total, 0.90)

    def test_stress(self):
        frozen = cases()
        ids = [
            i for i, (s, *_) in enumerate(frozen, 1) if s in decisions.EVIDENCE["main"]
        ]
        stress = json.loads((ROOT / "intent11/stress.json").read_text())
        self.assertEqual([r["case"] for r in stress], ids)
        for row in stress:
            self.assertEqual(assess(frozen[row["case"] - 1][3], row), row["result"])
            self.assertNotEqual(row["result"], "误送审")
            if "confirmed" in row:
                self.assertEqual(row["route"], "ask")
                self.assertEqual(
                    row["confirmed"], frozen[row["case"] - 1][3].split(",")
                )
