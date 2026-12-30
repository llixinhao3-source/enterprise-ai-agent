"""Cross-layer checks with temporary departments and local tools."""

import csv
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import service
from api import app
from compare_plans import compare


class Quality(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(
            patch.dict(
                os.environ, TASK_DB=tmp + "/q.db", LOCAL_MODEL="", AGENT_RAG="tags"
            )
        )
        self.c = self.enterContext(TestClient(app))
        self.data = {
            "scenario": "logistics",
            "text": "外箱破损",
            "extra": ["ticket", "note"],
        }

    def test_retry(self):
        self.assertEqual(self.c.post("/jobs", json=self.data).status_code, 201)
        with patch.dict(service.TOOLS, ticket=("demo", lambda db, text: 1 / 0)):
            self.c.post("/jobs/1/decision", json={"approved": True})
        get = lambda: self.c.get("/jobs/1/trace").json()
        initial = get()
        self.assertEqual(
            [s["stage"] for s in initial["trace"]["stages"]],
            ["retriever", "planner", "reviewer"],
        )
        self.assertEqual(initial["signal"], "工具执行失败")
        self.assertEqual(
            [t["outcome"] for t in initial["tools"]], ["rolled_back", "failed"]
        )
        self.assertEqual(self.c.post("/jobs/1/retry").status_code, 200)
        self.assertIsNone(get()["signal"])
        self.assertEqual([t["attempt"] for t in get()["tools"]], [1, 1, 2, 2, 2])
        self.assertEqual(get()["trail"][-1]["action"], "executed")

    def test_prejob(self):
        with patch.object(
            service, "dispatch", side_effect=service.WorkerUnavailable("private")
        ):
            self.assertEqual(self.c.post("/jobs", json=self.data).status_code, 409)
        d = self.c.get("/dashboard").json()
        self.assertEqual(d["total"], 0)
        self.assertEqual(
            d["quality"]["failed_stages"], [["retriever", "WorkerUnavailable", 1]]
        )
        self.assertNotIn("private", str(d))

    def test_feedback_versions_and_access(self):
        roles = {
            "a.ops": {
                "a": {"submitter": "a", "reviewer": "ar"},
                "b": {"reviewer": "b", "submitter": "bs"},
            },
            "b.ops": {"c": {"reviewer": "c"}},
        }

        def login(token):
            self.c.headers["Authorization"] = "Bearer " + token

        with patch.dict(os.environ, WORKFLOW_MEMBERS=json.dumps(roles)):
            login("a")
            self.c.post("/jobs", json=self.data)
            f = {"label": "extra_step", "expected": 0, "correction": "只登记运输异常"}
            for token, code in [
                ("a", 403),
                ("ar", 409),
                ("c", 409),
                ("b", 200),
                ("b", 409),
            ]:
                login(token)
                self.assertEqual(
                    self.c.post("/jobs/1/feedback", json=f).status_code, code
                )
            q = self.c.get("/dashboard").json()["quality"]
            self.assertEqual(q["samples"], [[1, "多余步骤"]])
            self.assertEqual(q["aligned"], 0)
            self.assertEqual(
                self.c.post(
                    "/jobs/1/feedback", json={**f, "expected": 1, "correction": ""}
                ).status_code,
                409,
            )
            self.assertEqual(
                self.c.post(
                    "/jobs/1/feedback", json={"expected": 1, "label": "correct"}
                ).status_code,
                200,
            )
            job = self.c.get("/jobs/1").json()
            self.assertEqual(job["status"], "pending")
            self.assertEqual(job["attempts"], [])
            self.assertEqual(len(self.c.get("/jobs/1/trace").json()["feedback"]), 2)
            login("a")
            q = self.c.get("/dashboard").json()["quality"]
            self.assertEqual([q["reviewed"], q["aligned"], q["traced"]], [1, 1, 1])
            login("bs")
            self.assertEqual(self.c.get("/jobs/1/trace").status_code, 409)
            self.assertEqual(self.c.get("/dashboard").json()["quality"]["reviewed"], 0)

    def test_paired_snapshot(self):
        root = Path(__file__).parent
        with (root / "business/paired.csv").open() as src:
            questions = list(csv.DictReader(src))
        runs = {}
        for mode in ["text", "routed", "hybrid"]:
            result = json.loads(
                (root / "experiments/paired" / f"run64-{mode}.json").read_text()
            )
            runs[mode] = result
            total = calls = 0
            for i, (q, r) in enumerate(zip(questions, result["cases"], strict=True), 1):
                self.assertEqual(r["id"], i)
                ok = q["expected"] == r["actual"]
                if q["expected"] == "pending":
                    ok = (
                        ok
                        and q["citation"] == r["citation"]
                        and q["steps"] == r["actions"]
                    )
                if q["expected"] == "ask":
                    ok = ok and bool(r["question"]) and r["field"] == q["field"]
                self.assertEqual(ok, r["correct"])
                total += int(ok)
                calls += sum(u["calls"] for u in r["usage"])
            self.assertEqual(
                (total, calls),
                (result["summary"]["correct"], result["summary"]["calls"]),
            )
        self.assertEqual(compare(runs["routed"], runs["hybrid"])["neither"], [17, 18])
