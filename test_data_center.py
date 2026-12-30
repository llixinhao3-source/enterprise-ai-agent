import base64
import io
import json
import os
import tempfile
import unittest
from unittest.mock import patch

from docx import Document
from fastapi.testclient import TestClient

import data_center as dc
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
