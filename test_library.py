import json
import os
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import media_probe
from api import app


class LibraryTests(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(
            patch.dict(
                os.environ,
                TASK_DB=tmp + "/db",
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
                    "alice": {"submitter": "alice"},
                    "bob": {"submitter": "bob"},
                    "admin": {"admin": "root"},
                },
                "org.hr": {"alice": {"submitter": "other"}},
            }
        )
        self.client = self.enterContext(TestClient(app))

    def call(self, key="alice", path="", data=None, status=200, scene="training"):
        method = "DELETE" if data == "delete" else "POST" if data else "GET"
        r = self.client.request(
            method,
            "/library/" + scene + path,
            json=data if method == "POST" else None,
            headers={"Authorization": "Bearer " + key},
        )
        self.assertEqual(r.status_code, status, r.text[:200])
        return r.json()

    def add(
        self,
        key="alice",
        dept=False,
        status=200,
        body="岗前培训时间为周三上午\n培训地点为东楼",
    ):
        return self.call(
            key,
            "/sources",
            {"title": "内部安排", "body": body, "department": dept},
            status,
        )

    def ask(self, q, n=0, status=200):
        return self.call("alice", "/ask", {"question": q, "expected": n}, status)

    def test_private(self):
        ref = self.add()["id"]
        self.ask("培训时间")
        for info in [self.call(k) for k in ("bob", "root", "other")] + [
            self.call(scene="support")
        ]:
            self.assertNotIn(ref, str(info))
            self.assertFalse(info["history"])
        self.call("bob", "/sources/" + ref, "delete", 409)
        self.assertIn(ref, str(self.call()))

    def test_department(self):
        self.add(dept=True, status=403)
        ref = self.add("root", True)["id"]
        self.assertIn(ref, str(self.call("bob")))
        self.assertNotIn(ref, str(self.call("other")))
        first = self.ask("培训时间")["history"][-1]
        self.assertEqual(self.ask("那地点呢", first["id"])["citations"][0]["line"], 2)
        path = "/sources/" + ref + "?department=true"
        self.call("bob", path, "delete", 403)
        self.call("root", path, "delete")
        for row in self.call()["history"]:
            self.assertTrue(row["removed"])
            self.assertFalse(row["citations"])

    def test_revision(self):
        ref = self.add()["id"]
        n = 0
        for i in range(11):
            result = self.ask("培训时间", n)
            n = result["history"][-1]["id"]
        self.assertEqual(len(result["history"]), 10)
        self.ask("那地点呢", 0, 409)
        self.call("alice", "/history", "delete")
        self.assertFalse(self.call()["history"])
        self.assertIn(ref, str(self.call()))
        self.assertFalse(self.ask("那地点呢")["citations"])

    def test_limits(self):
        for body in ["a" * 601, "a\n" * 129, ("例" * 500 + "\n") * 12, "  "]:
            self.add(status=409, body=body)
        self.add(body="领用编号为 A017")
        self.assertFalse(self.ask("领用编号 A018")["citations"])

    def test_missing_decoder(self):
        with (
            patch("media_probe.shutil.which", return_value=None),
            self.assertRaisesRegex(ValueError, "FFmpeg"),
        ):
            media_probe.analyze("/9j/", False)
        with self.assertRaises(ValueError):
            media_probe.decode("/9j/", True)

    def test_line_numbers(self):
        self.add(
            body="""

培训地点为东楼"""
        )
        self.assertEqual(self.ask("培训地点")["citations"][0]["line"], 3)

    def test_shared_role(self):
        del os.environ["WORKFLOW_MEMBERS"]
        os.environ.update(
            WORKFLOW_ADMIN="root", WORKFLOW_SUBMITTER="alice", WORKFLOW_REVIEWER="bob"
        )
        self.add(status=409)
        self.add("root", True)
        self.assertFalse(self.call()["personal"])
        result = self.ask("培训时间")
        self.assertTrue(result["citations"])
        self.assertFalse(result["history"])
