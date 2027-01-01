import json
import os
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import service
import strategy
import triage
from api import app


class Strategy(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(
            patch.dict(
                os.environ,
                TASK_DB=tmp + "/tasks",
                AGENT_RAG="tags",
                LOCAL_MODEL="",
                AGENT_PLANNERS='{"default":"mock"}',
            )
        )
        self.client = self.enterContext(TestClient(app))
        self.body = {
            "enabled": True,
            "direct": ["保存"],
            "pause": [],
            "complex": True,
            "expected": 0,
        }
        self.path = "/routing/operations"

    def test_matrix(self):
        for scene in strategy.SCENES:
            for active in (True, False):
                for complex_review in (True, False):
                    config = triage.candidate(
                        active, triage.DEFAULTS["direct"][scene], [], complex_review
                    )
                    rows = strategy.check(scene, {"revision": 1, **config})
                    self.assertTrue(all(x["passed"] for x in rows), rows)
                    self.assertEqual(len(rows), 5)

    def test_atomic_gate_and_preview(self):
        bad = {**self.body, "pause": ["周一"]}
        preview = self.client.post(self.path + "/preview", json=bad)
        self.assertFalse(preview.json()["passed"])
        self.assertEqual(self.client.put(self.path, json=bad).status_code, 409)
        self.assertEqual(self.client.get(self.path).json()["revision"], 0)
        preview = self.client.post(self.path + "/preview", json=self.body)
        self.assertEqual(
            [r["path"] for r in preview.json()["rows"]],
            ["rules", "model", "stop", "stop", "review"],
        )
        self.assertEqual(self.client.get(self.path).json()["revision"], 0)
        self.assertEqual(self.client.put(self.path, json=self.body).status_code, 200)
        self.assertEqual(
            self.client.post(self.path + "/preview", json=self.body).status_code, 409
        )
        self.assertEqual(
            self.client.put(self.path, json={**bad, "expected": 1}).status_code, 409
        )
        self.assertEqual(self.client.get(self.path).json()["revision"], 1)

    def test_human_review(self):
        body = {
            "scenario": "operations",
            "text": "周一复盘纪要请保存并公开 发布",
            "auto_plan": True,
        }
        self.assertEqual(self.client.post("/jobs", json=body).status_code, 409)
        roster = {
            "org.ops": {
                "alice": {"submitter": "s", "reviewer": "self"},
                "bob": {"reviewer": "b"},
                "eve": {"reviewer": "e"},
                "lead": {"admin": "admin"},
            }
        }

        def login(key):
            self.client.headers["Authorization"] = "Bearer " + key

        os.environ["WORKFLOW_MEMBERS"] = json.dumps(roster)
        login("s")
        self.assertEqual(
            self.client.post(self.path + "/preview", json=self.body).status_code, 403
        )
        with patch.object(service, "dispatch", wraps=service.dispatch) as dispatch:
            r = self.client.post("/jobs", json=body)
            self.assertEqual(r.status_code, 201, r.text[:140])
            job = r.json()
            self.assertNotIn("selector", [c.args[0] for c in dispatch.call_args_list])
        self.assertEqual(job["context"]["routing"]["path"], "review")
        self.assertEqual(job["approval"]["required"], 2)
        self.assertEqual(job["steps"][0][0], "note")
        self.assertEqual(len(job["steps"]), 1)
        for actor, code in [("self", 409), ("b", 200), ("b", 409), ("e", 200)]:
            login(actor)
            r = self.client.post("/jobs/1/decision", json={"approved": True})
            self.assertEqual(r.status_code, code, r.text[:100])
            if code == 200:
                self.assertEqual(
                    r.json()["status"], "done" if actor == "e" else "pending"
                )
                self.assertEqual(len(r.json()["attempts"]), int(actor == "e"))
        login("s")
        r = self.client.post("/jobs", json={**body, "auto_plan": False})
        self.assertEqual(r.json()["approval"]["required"], 2)
        login("b")
        self.assertEqual(
            self.client.post("/jobs/2/decision", json={"approved": False}).json()[
                "status"
            ],
            "rejected",
        )

    def test_regression_blocks_save_without_preview(self):
        url = "/routing/training"
        enabled = {
            **self.body,
            "complex": False,
            "direct": triage.DEFAULTS["direct"]["training"],
        }
        self.assertEqual(self.client.put(url, json=enabled).status_code, 200)
        candidate = {**enabled, "expected": 1, "complex": True}
        self.assertEqual(self.client.put(url, json=candidate).status_code, 409)
        self.assertFalse(self.client.get(url).json()["complex"])
        self.assertEqual(
            self.client.post(url + "/preview", json=candidate).json()["losses"][0][
                "case"
            ],
            41,
        )

    def test_no_auto_release_when_cost_or_quality_unknown(self):
        self.assertIsNone(strategy.recommendations("support")["pick"])
        self.assertEqual(strategy.recommendations("training")["pick"], "hybrid")
        self.assertIsNone(strategy.recommendations("training", deadline=1)["pick"])
        row = next(
            r
            for r in strategy.RUNS["hybrid"]["rows"]
            if r["scene"] == "training" and r["usage"]
        )
        with patch.dict(row["usage"], estimated_cny=None):
            self.assertIsNone(strategy.recommendations("training")["pick"])

    def test_replay_reports_real_regressions(self):
        actual = []
        for s in strategy.SCENES:
            base = {
                **triage.candidate(True, triage.DEFAULTS["direct"][s], []),
                "revision": 1,
            }
            for loss in strategy.replay(s, base, {**base, "complex": True})["losses"]:
                actual.append(loss["case"])
        results = strategy.RUNS
        observed = [
            a["case"]
            for a, b in zip(
                results["hybrid"]["rows"], results["complex"]["rows"], strict=True
            )
            if a["correct"] and not b["correct"]
        ]
        self.assertEqual(sorted(actual), observed)
