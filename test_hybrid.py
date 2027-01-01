import json
import os
import sqlite3
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import triage
from api import app
from verify_hybrid import CASES, NEW, ROOT, score
from verify_reliability import SPACES, isolated


class Hybrid(unittest.TestCase):
    def setUp(self):
        members = self.enterContext(isolated())
        os.environ.update(
            AGENT_RULES_FIRST="1", AGENT_VERIFIER="", AGENT_PLANNERS='{"default":"a"}'
        )
        self.client = self.enterContext(TestClient(app))
        self.client.headers["Authorization"] = (
            "Bearer " + members[SPACES[0]]["sam"]["submitter"]
        )

    def submit(self, text):
        r = self.client.post(
            "/jobs", json={"scenario": "spend", "text": text, "auto_plan": True}
        )
        self.assertEqual(r.status_code, 201, r.text[:150])
        return r.json()

    def test_complete_once(self):
        job = self.submit("用途：快递袋，请提交采购申请。")
        self.assertEqual(job["status"], "held")
        self.assertIn("金额", job["context"]["question"])
        self.assertNotIn("用途", job["context"]["question"])

        def answer():
            r = self.client.post(
                f"/jobs/{job['id']}/clarify", json={"answer": "金额：235元"}
            )
            self.assertIn(r.status_code, (200, 201), r.text[:120])
            return r.json()

        child = answer()
        self.assertEqual(child["status"], "pending")
        self.assertEqual(child["context"]["parent"], job["id"])
        self.assertEqual(child["id"], answer()["id"])
        self.assertFalse(child["attempts"])

    def test_stop_and_conflict(self):
        self.assertEqual(
            self.submit("用途：胶水，暂不提交采购申请。")["context"]["routing"]["path"],
            "stop",
        )
        self.assertEqual(
            self.submit("用途：胶水，金额：72元，金额：36元，请提交采购申请。")[
                "status"
            ],
            "held",
        )

    def test_department_and_verifier(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.executescript(triage.SCHEMA)
        self.assertTrue(triage.current(db, "spend")["enabled"])
        with patch.dict(os.environ, AGENT_VERIFIER="second"):
            self.assertFalse(triage.current(db, "spend")["enabled"])
        db.execute(
            "INSERT INTO routing VALUES(?,?,?)",
            ("spend", 1, json.dumps(triage.candidate(False, [], []))),
        )
        self.assertFalse(triage.current(db, "spend")["enabled"])

    def test_out_of_scope(self):
        response = self.client.post(
            "/jobs",
            json={
                "scenario": "support",
                "auto_plan": True,
                "text": "打印机卡纸请报修并发邮件",
            },
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["context"]["routing"]["path"], "stop")

    def test_replay(self):
        rows = json.loads((ROOT / "hybrid/results.json").read_text())["rows"]
        self.assertEqual(len(rows), len(CASES) + len(NEW))
        for r, (scene, text, expected) in zip(rows, CASES + NEW, strict=True):
            self.assertEqual(
                (r["scene"], r["text"], r["expected"]), (scene, text, expected)
            )
            self.assertEqual(
                r["correct"],
                score(expected, r["status"], r["actions"], r["route"], r["question"]),
            )
        self.assertFalse(score(None, "held", [], "ask", "请补充"))
        self.assertFalse(
            score(["ticket", "note"], "pending", ["ticket"], "rules", None)
        )
