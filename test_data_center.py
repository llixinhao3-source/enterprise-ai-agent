import base64
import io
import json
import os
import tempfile
import unittest
from datetime import date
from unittest.mock import patch

from docx import Document
from fastapi.testclient import TestClient

import data_center as dc
import document_analysis as da
from api import app


class Documents(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(
            patch.dict(
                os.environ,
                TASK_DB=tmp + "/db",
                DOCUMENT_MODEL="",
                LOCAL_MODEL="",
                AGENT_RAG="tags",
                KNOWLEDGE_SEARCH="",
            )
        )
        for k in list(os.environ):
            if k.startswith("WORKFLOW_"):
                del os.environ[k]
        os.environ["WORKFLOW_MEMBERS"] = json.dumps(
            {
                "org.ops": {
                    "admin": {"admin": "root"},
                    "alice": {"submitter": "alice"},
                },
                "org.hr": {"admin": {"admin": "other"}},
            }
        )
        self.client = self.enterContext(TestClient(app))

    def call(self, path="", data=None, status=200, actor="root", scene="operations"):
        url = "/library/" + scene + ("/files" + path if path != "library" else "")
        r = self.client.request(
            "POST" if data is not None else "GET",
            url,
            json=data,
            headers={"Authorization": "Bearer " + actor},
        )
        self.assertEqual(r.status_code, status, r.text[:250])
        return r.json()

    def test_lifecycle(self):
        files = self.call("/examples")
        data = {"files": files}
        self.call("/preview", data, 403, "alice")
        preview = self.call("/preview", data)
        self.assertFalse(self.call()["files"])
        self.assertEqual(
            preview["report"]["counts"],
            {"verified": 1, "invalid": 1, "single": 1, "conflict": 1, "unmatched": 0},
        )
        self.assertEqual(len(preview["report"]["rows"][0]["evidence"]), 3)
        data["token"] = preview["token"]
        self.assertEqual(self.call("/publish", data)["report"]["total"], "100.00")
        self.call("/publish", data, 409)
        self.assertFalse(self.call(actor="other")["files"])
        self.assertFalse(self.call(scene="training")["files"])
        self.assertEqual(
            len(
                [
                    s
                    for s in self.call("library", actor="alice")["sources"]
                    if s["kind"] == "file"
                ]
            ),
            3,
        )
        self.assertEqual(
            self.call("/review", {}, actor="alice")["priority"], "conflict"
        )
        doc = Document()
        table = doc.add_table(rows=2, cols=2)
        for row, cells in zip(
            table.rows, [["订单号", "金额"], ["A02", "20"]], strict=True
        ):
            for cell, t in zip(row.cells, cells, strict=True):
                cell.text = t
        buf = io.BytesIO()
        doc.save(buf)
        change = {
            "files": [
                {
                    "name": files[1]["name"],
                    "content": base64.b64encode(buf.getvalue()).decode(),
                }
            ]
        }
        change["token"] = self.call("/preview", change)["token"]
        revised = self.call("/publish", change)
        self.assertEqual(revised["report"]["total"], "120.00")
        self.assertFalse(any(f["history"] for f in self.call(actor="alice")["files"]))
        path = (
            "/"
            + next(f["history"][0]["id"] for f in revised["files"] if f["history"])
            + "/restore"
        )
        self.call(path, {"expected": 2}, 409, "other")
        self.call(path, {"expected": 2}, 403, "alice")
        self.assertEqual(self.call(path, {"expected": 2})["report"]["total"], "100.00")
        self.call(path, {"expected": 2}, 409)

    def test_training(self):
        files = self.call("/examples", scene="training")
        report = self.call("/preview", {"files": files}, scene="training")["report"]
        self.assertEqual((report["total"], report["unit"]), ("100", "人"))

    def test_reject(self):
        f = self.call("/examples")[1]
        for bad in [
            [{"name": "bad.pdf", "content": "YQ=="}],
            [f, dict(f, name="copy.docx")],
            [dict(f, name="../a.docx")],
        ]:
            self.call("/preview", {"files": bad}, 409)
        self.assertFalse(self.call()["files"])

    def test_cleaning(self):
        r = dc.rule("operations")
        self.assertEqual(
            dc.fields("订单号：００１｜金额：￥1,020.50元", r), ("001", "1020.50")
        )
        for v in ["1,2", "-3", "1.001", "NaN", "2人", "3|金额:3"]:
            self.assertEqual(dc.fields("订单号:A|金额:" + v, r), ("A", None))
        lines = [["1", "订单号:A|金额:5"]] * 2 + [["2", "正文"]]
        report = dc.report("operations", {"x": {"rev": 1, "lines": lines}})
        self.assertEqual(report["counts"]["single"], 1)
        self.assertEqual(report["counts"]["unmatched"], 1)
        self.assertEqual(report["total"], "0.00")

    def test_analysis_scope(self):
        files = self.call("/examples")
        token = self.call("/preview", {"files": files})["token"]
        self.call("/publish", {"files": files, "token": token})
        query = {"question": "本月哪些订单存在金额异常，涉及多少钱，分别由谁处理？"}
        result = self.call("/analyze", query, actor="alice")
        self.assertEqual(
            result["totals"], {"verified": "0.00", "single": "40.00", "spread": "10.00"}
        )
        self.assertEqual(result["owners"], {"林二": 2, "陈一": 1})
        self.assertEqual([r["key"] for r in result["rows"]], ["A02", "A03", "A04"])
        self.assertFalse(self.call("/analyze", query, actor="other")["rows"])
        self.call("/analyze", query, 409, scene="training")
        self.call("/analyze", dict(**query, scene="training"), 422)
        self.assertEqual(
            self.call("/analyze", {"question": "本月核对一致的金额合计是多少？"})[
                "totals"
            ]["verified"],
            "100.00",
        )

    def test_query_boundaries(self):
        now = date(2027, 1, 1)
        for q in ["上个月有哪些订单不一致", "2026年12月订单冲突", "2026-12冲突"]:
            self.assertEqual(da.parse("operations", q, now), ("2026-12", "conflict"))
        for q in [
            "上月和本月金额",
            "本月冲突和单一来源",
            "总额大于1000",
            "去年异常",
            "删除记录",
            "2026年13月工单",
            "查张三的订单",
            "",
        ]:
            with self.assertRaises(ValueError):
                da.parse("operations", q, now)
        self.assertEqual(
            da.parse("training", "本月培训人数合计", now), ("2027-01", "all")
        )

    def test_ambiguous_metadata(self):
        docs = {}
        for i, (v, d, name) in enumerate(
            [
                ("10.10", "2026-12-01", "甲"),
                ("20.23", "2026-12-01", "乙"),
                ("15.70", "", ""),
            ]
        ):
            docs[str(i)] = {
                "rev": 1,
                "lines": [
                    ["1", f"订单号:A|金额:{v}|日期:{d}|负责人:{name}"],
                    ["2", "订单号:B|金额:20"],
                    ["3", f"订单号:C|金额:2|日期:2026-12-0{i + 1}"],
                    ["4", "订单号:D|金额:3|日期:2026-02-30"],
                    ["5", "订单号:E|金额:9|日期:2026-11-01"],
                ],
            }
        snap = {
            "scene": "operations",
            "report": dc.report("operations", docs),
            "files": [],
        }
        answer = da.analyze(snap, "2026年12月全部记录")
        self.assertEqual(answer["totals"]["spread"], "10.13")
        self.assertEqual(answer["owners"], {"负责人冲突": 1})
        self.assertEqual(
            [r["reason"] for r in answer["excluded"]],
            ["日期缺失", "日期冲突", "日期无效"],
        )
        self.assertEqual(da.analyze(snap, "全部记录")["totals"]["verified"], "34.00")

    def test_question_matrix(self):
        cases = json.loads(
            (dc.ROOT / "experiments/analysis/questions.json").read_text()
        )
        for scene, question, *expected in cases:
            with self.subTest(question=question):
                if expected:
                    self.assertEqual(
                        da.parse(scene, question, date(2027, 1, 1)), tuple(expected)
                    )
                else:
                    with self.assertRaises(ValueError):
                        da.parse(scene, question, date(2027, 1, 1))

    def test_monthly_cases(self):
        files = self.call("/examples?history=true")

        def publish(batch):
            token = self.call("/preview", {"files": batch})["token"]
            self.call("/publish", {"files": batch, "token": token})

        publish(files)
        period = da.today().isoformat()[:7]
        report = self.call("/monthly", {"period": period})
        self.assertEqual((report["mom"], report["yoy"]), ("+25.00%", "+100.00%"))
        self.assertFalse(
            self.call("/monthly", {"period": period}, actor="other")["months"][0][
                "rows"
            ]
        )
        rows = report["months"][0]["rows"]
        payload = {
            "period": period,
            "key": "A02",
            "fingerprint": rows[1]["fingerprint"],
            "assignee": "alice",
        }
        self.call("/cases", payload, 403, "alice")
        self.call("/cases", dict(payload, assignee="unknown"), 409)
        self.call(
            "/cases", dict(payload, key="A01", fingerprint=rows[0]["fingerprint"]), 409
        )
        case = self.call("/cases", payload)[0]
        self.call("/cases", payload, 409)
        self.assertEqual(self.call("/cases", actor="alice")[0]["id"], case["id"])
        self.assertFalse(self.call("/cases", actor="other"))
        path = "/cases/" + case["id"]
        action = {"action": "submit", "expected": 1, "note": "已核对"}
        self.call(path, action, 409)
        self.call(path, action, actor="alice")
        self.call(path, action, 409, "alice")
        self.call(path, {"action": "close", "expected": 2}, 409)
        self.call(path, {"action": "return", "expected": 2, "note": "请提交修订"})
        self.call(path, dict(action, expected=3), actor="alice")
        doc = Document()
        doc.add_paragraph("订单号:A02 | 金额:20")
        buf = io.BytesIO()
        doc.save(buf)
        publish(
            [
                {
                    "name": files[1]["name"],
                    "content": base64.b64encode(buf.getvalue()).decode(),
                }
            ]
        )
        self.call(path, {"action": "close", "expected": 4}, 409, "alice")
        self.assertEqual(
            self.call(path, {"action": "close", "expected": 4})[0]["state"], "closed"
        )
        self.call("/cases", payload, 409)

    def test_period_split(self):
        import monthly

        self.assertEqual(monthly.shift("2027-01", -1), "2026-12")
        self.assertEqual(monthly.change("100", "0"), "基数为零")
        self.assertEqual(monthly.change(None, "100"), "缺少核实数据")
        docs = {
            name: {
                "rev": 1,
                "lines": [
                    ["1", "订单号:X|金额:50|日期:2026-12-01"],
                    ["2", "订单号:X|金额:80|日期:2027-01-01"],
                ],
            }
            for name in ["a", "b"]
        }
        docs["c"] = {"rev": 1, "lines": [["3", "订单号:X|金额:99"]]}
        grouped, excluded = monthly.split("operations", docs)
        self.assertEqual(excluded[0]["reason"], "跨月归属不明")
        self.assertEqual(
            monthly.one("operations", grouped, "2027-01")["amount"], "80.00"
        )
        self.assertEqual(
            monthly.one("operations", grouped, "2026-12")["amount"], "50.00"
        )
