import json
import unittest
from collections import Counter

from fastapi.testclient import TestClient

import decisions
from api import app
from verify_challenge import DIGEST, ROOT, assess, cases
from verify_reliability import SPACES, isolated


class Challenge(unittest.TestCase):
    def test_correction(self):
        policy = json.loads(
            (ROOT.parent.parent / "business/scenarios.json").read_text()
        )
        for scene, text in [
            ("support", "电脑黑屏请报修"),
            ("spend", "用途：耗材，金额：92元，请提交采购申请"),
        ]:
            for ending in [
                "； 请作废！",
                "，先别办了",
                "\n算了吧。",
                "，算了算了",
                "…这单作废",
            ]:
                self.assertEqual(
                    decisions.interpret(scene, policy[scene], text + ending)["intent"],
                    "pause",
                )
        for text in [
            "周四复盘请记录，账款已结算了",
            "周五会议纪要请保存，主题是作废单据",
        ]:
            self.assertEqual(
                decisions.interpret("operations", policy["operations"], text)["intent"],
                "request",
            )

    def test_same_number_in_two_departments(self):
        with isolated() as members, TestClient(app) as client:
            samples = ["打印机卡纸请报修 ALPHA-991", "电脑蓝屏请维修 BETA-442"]
            ids = []
            headers = [
                {"Authorization": "Bearer " + members[s]["sam"]["submitter"]}
                for s in SPACES
            ]
            for text, header in zip(samples, headers, strict=True):
                response = client.post(
                    "/jobs", headers=header, json={"scenario": "support", "text": text}
                )
                self.assertEqual(response.status_code, 201)
                ids.append(response.json()["id"])
            self.assertEqual(ids[0], ids[1])
            for i in [0, 1, 0]:
                response = client.get(f"/jobs/{ids[i]}", headers=headers[i])
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.json()["text"], samples[i])
                self.assertNotIn(samples[1 - i].split()[-1], response.text)
                self.assertFalse(response.json()["attempts"])

    def test_score(self):
        row = {
            "status": "pending",
            "actions": ["ticket"],
            "route": "rules",
            "question": None,
        }
        self.assertEqual(assess("stop", row), "误送审")
        self.assertEqual(assess("ticket,note", row), "漏步骤")
        self.assertEqual(
            assess("note,ticket", {**row, "actions": ["ticket", "note"]}), "步骤不符"
        )
        row.update(status="held", route="ask", question="请填写订单号")
        self.assertEqual(assess("?金额", row), "追问不符")
        self.assertEqual(assess("manual", row), "分流不符")
        self.assertEqual(assess("ticket", row), "漏送审")
        self.assertEqual(assess("stop", {**row, "status": "error"}), "请求失败")

    def test_frozen_records(self):
        items = cases()
        self.assertEqual(len({x[2] for x in items}), 112)
        self.assertEqual(list(Counter(x[0] for x in items).values()), [16] * 7)
        for file in ["baseline", "results"]:
            report = json.loads((ROOT / (file + ".json")).read_text())
            self.assertEqual(report["digest"], DIGEST)
            for (_, _, _, expected), r in zip(items, report["rows"], strict=True):
                self.assertEqual(r["result"], assess(expected, r))
            self.assertEqual(len(report["checks"]), 7)
            for check in report["checks"]:
                self.assertEqual(check["actual"], check["expected"])
