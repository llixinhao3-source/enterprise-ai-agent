import json
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from fastapi.testclient import TestClient

import runtime
import service
import triage
from api import app


class Employee(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(
            patch.dict(
                os.environ, TASK_DB=tmp + "/db", LOCAL_MODEL="", AGENT_RAG="tags"
            )
        )
        for key in list(os.environ):
            if key.startswith("WORKFLOW_"):
                del os.environ[key]
        self.c = self.enterContext(TestClient(app))
        self.text = "打印机卡纸请报修，运单延误请登记并另建工单"

    def call(self, path, data=None, code=200, key=""):
        r = self.c.request(
            "POST" if data is not None else "GET",
            path,
            json=data,
            headers={"Authorization": "Bearer " + key},
        )
        self.assertEqual(r.status_code, code, r.text[:250])
        return r.json()

    def preview(self, text, key=""):
        return self.call("/intake/preview", {"text": text}, key=key)

    def plan(self, key=""):
        p = self.preview(self.text, key)
        self.assertEqual([x["scenario"] for x in p["items"]], ["support", "logistics"])
        self.assertEqual(p["items"][1]["steps"], [["shipment", 3], ["ticket", 2]])
        return {
            "text": self.text,
            "token": "sample-request-01",
            "signature": p["signature"],
        }

    def test_split(self):
        body = self.plan()
        self.assertEqual(self.call("/overview")["recent"], [])
        for _ in range(2):
            self.assertEqual(self.call("/intake/confirm", body)["jobs"], [1, 2])
        self.assertEqual(self.call("/jobs/1")["attempts"], [])
        self.call("/jobs/1/decision", {"approved": True})
        self.assertEqual(self.call("/jobs/2")["status"], "pending")
        self.call("/jobs/2/decision", {"approved": False})
        self.assertEqual(self.call("/jobs/1")["status"], "done")

    def test_parallel(self):
        body = self.plan()
        with ThreadPoolExecutor(2) as pool:
            self.assertEqual(
                list(
                    pool.map(
                        lambda _: self.call("/intake/confirm", body)["jobs"], range(2)
                    )
                ),
                [[1, 2], [1, 2]],
            )
        self.assertEqual(len(self.call("/overview")["recent"]), 2)

    def test_rollback(self):
        body = self.plan()
        original = runtime.record_locked

        def fail(db, *args):
            n = original(db, *args)
            if n == 2:
                raise ValueError("injected")
            return n

        with patch.object(runtime, "record_locked", fail):
            self.call("/intake/confirm", body, 409)
        self.assertEqual(self.call("/overview")["recent"], [])
        self.assertEqual(self.call("/intake/confirm", body)["jobs"], [1, 2])

    def test_incomplete(self):
        for text in [
            "请报修",
            "周三",
            "培训资料",
            "复盘请记录",
            "请登记物流异常",
            "天气情况",
            "电脑坏了请报修；培训资料",
        ]:
            self.assertEqual(self.preview(text)["state"], "ask", text)
        for text in [
            "打印机请报修，先不用了",
            "电脑怎么报修？",
            "培训已结束，先不要归档",
            "电脑请报修；请付款",
            "请归档培训资料这句话是示例",
            "电脑请报修；电脑请报修",
        ]:
            self.assertEqual(self.preview(text)["state"], "stop", text)
        self.assertEqual(self.call("/overview")["recent"], [])

    def test_four(self):
        t = self.text + "；培训已完成请归档；周一复盘请记录"
        p = self.preview(t)
        self.assertEqual(len(p["items"]), 4)
        self.assertEqual(
            self.call(
                "/intake/confirm",
                {"text": t, "token": "group-of-four-001", "signature": p["signature"]},
            )["jobs"],
            [1, 2, 3, 4],
        )

    def test_stale(self):
        self.text = "西区" + self.text
        body = self.plan()
        self.call("/intake/confirm", body | {"text": "电脑请报修"}, 409)
        with service.database() as db:
            with self.assertRaisesRegex(ValueError, "分流回归"):
                triage.save(db, "support", 0, True, [], ["卡纸"])
            triage.save(db, "support", 0, True, [], ["西区打印机"])
        self.call("/intake/confirm", body, 409)
        self.assertEqual(self.call("/overview")["recent"], [])

    def test_members(self):
        os.environ["WORKFLOW_MEMBERS"] = json.dumps(
            {
                "org.ops": {
                    "alice": {"submitter": "alice", "reviewer": "own"},
                    "bob": {"submitter": "bob", "reviewer": "one"},
                    "cai": {"reviewer": "two"},
                }
            }
        )
        body = self.plan("alice")
        self.call("/intake/confirm", body, 409, "bob")
        self.call("/intake/confirm", body, 403, "one")
        self.call("/intake/confirm", body, key="alice")
        self.call("/jobs/2/decision", {"approved": True}, 409, "own")
        for who, status in [("one", "pending"), ("two", "done")]:
            self.assertEqual(
                self.call("/jobs/2/decision", {"approved": True}, key=who)["status"],
                status,
            )
        data = {"expected": 0, "resolved": False, "note": "仍需处理", "minutes": -4}
        self.call("/jobs/2/outcome", data, 409, "bob")
        self.call("/jobs/2/outcome", data, 403, "one")
        self.call("/jobs/2/outcome", data, key="alice")
        self.call("/jobs/2/outcome", data, 409, "alice")
        self.assertEqual(self.call("/dashboard", key="bob")["outcomes"]["count"], 0)
        self.assertEqual(
            self.call("/dashboard", key="one")["outcomes"]["unresolved"], [2]
        )
        self.call(
            "/jobs/2/outcome",
            {"expected": 1, "resolved": True, "minutes": 5},
            key="alice",
        )
        self.assertEqual(
            self.call("/dashboard", key="alice")["outcomes"],
            {"count": 1, "resolved": 1, "minutes": 5, "timed": 1, "unresolved": []},
        )

    def test_join_and_extra(self):
        self.assertEqual(self.preview("打印机请报修")["state"], "ask")
        plan = self.preview("打印机卡纸请报修，另外保存沟通记录；培训完成请归档")
        self.assertEqual(len(plan["items"]), 2)
        self.assertEqual(plan["items"][0]["steps"], [["ticket", 2], ["note", 1]])
        self.assertEqual(len(self.preview("电脑坏了请报修并归档培训资料")["items"]), 2)

    def test_no_partial_on_review_hold(self):
        body = self.plan()
        original = service.dispatch

        def review(role, data):
            if role == "reviewer" and data["scenario"] == "logistics":
                return {"verdict": "hold", "reason": "需要补充", "usage": []}
            return original(role, data)

        with patch.object(service, "dispatch", side_effect=review):
            self.call("/intake/confirm", body, 409)
        self.assertEqual(self.call("/overview")["recent"], [])

    def test_mixed_negative(self):
        for phrase in ("周一复盘别保存", "课程结束不用归档", "外箱破损勿登记"):
            self.assertEqual(self.preview("电脑故障报修；" + phrase)["state"], "stop")
        self.assertEqual(self.call("/overview")["recent"], [])
