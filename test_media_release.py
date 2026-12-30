import hashlib
import json
import os
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import media_release as releases
import model_gateway
import service
from api import app


class ReleaseTests(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(
            patch.dict(
                os.environ,
                TASK_DB=tmp + "/db",
                MEDIA_MODEL="",
                LOCAL_MODEL="",
                AGENT_RAG="tags",
                PRODUCTION_GOALS="restore,clip,color",
            )
        )
        for name in list(os.environ):
            if name.startswith("WORKFLOW_"):
                del os.environ[name]
        self.c = self.enterContext(TestClient(app))
        self.root = "/media-release"
        self.brief = {
            "text": "把暗处细节提出来，再做培训视频",
            "digest": hashlib.sha256(b"demo").hexdigest(),
            "size": 4,
        }

    def call(self, path, data=None, status=200, key="admin"):
        res = self.c.request(
            "POST" if data is not None else "GET",
            path,
            json=data,
            headers={"Authorization": "Bearer " + key},
        )
        self.assertEqual(res.status_code, status, res.text[:180])
        return res.json()

    def ready(self):
        n = self.call(
            "/jobs",
            {"scenario": "training", "text": "培训完成请归档"},
            201,
            key="staff",
        )["id"]
        self.call(f"/jobs/{n}/decision", {"approved": True}, key="review")
        return f"/jobs/{n}/production/"

    def deploy(self, ver, pct, run=None, status=200):
        return self.call(
            self.root + "/rollout",
            {"expected": ver, "percent": pct, "run": run},
            status,
        )

    def test_correction_and_isolation(self):
        os.environ["WORKFLOW_MEMBERS"] = json.dumps(
            {
                "org.ops": {
                    "owner": {"submitter": "staff"},
                    "manager": {"admin": "admin"},
                    "reviewer": {"reviewer": "review"},
                },
                "org.hr": {"manager": {"admin": "hr"}},
            }
        )
        path = self.ready()
        preview = self.call(path + "preview", self.brief, key="staff")
        body = {**self.brief, "revision": preview["revision"]}
        self.call(
            path + "correction", {**body, "suggestion": "restore_clip"}, key="staff"
        )
        self.call(path + "confirm", body, 409, "staff")
        self.call(self.root, status=403, key="staff")
        self.call(self.root + "/replay", {}, 403, "staff")
        self.assertFalse(self.call(self.root, key="hr")["cases"])
        case = self.call(self.root)["cases"][0]
        self.assertIsNone(case["expected"])
        report = self.call(self.root + "/replay", {})
        self.assertEqual(report["count"], 52)
        self.call(
            self.root + "/cases/" + str(case["id"]),
            {"text": case["brief"], "expected": "restore_clip"},
        )
        self.deploy(0, 10, report["id"], 409)
        self.assertEqual(self.call(self.root + "/replay", {})["count"], 53)

    def test_rollout(self):
        path = self.ready()
        plan = self.call(path + "preview", self.brief)
        self.assertEqual(plan["policy"], "7.4")
        run = self.call(self.root + "/replay", {})["id"]
        self.deploy(0, 100, run, 409)
        self.deploy(0, 10, run)
        self.deploy(0, 25, run, 409)
        with service.database() as db:
            first = [releases.route(db, i)[1] for i in range(500)]
            self.assertTrue(0 < sum(first) < 500)
            self.assertEqual(first, [releases.route(db, i)[1] for i in range(500)])
        self.deploy(1, 100, run)
        self.call(path + "confirm", {**self.brief, "revision": plan["revision"]}, 409)
        current = self.call(path + "preview", self.brief)
        self.assertEqual(current["choice"], "restore_clip")
        self.assertEqual(current["policy"], "7.5")
        self.deploy(2, 0)
        self.assertEqual(self.call(path + "preview", self.brief)["policy"], "7.4")

    def test_automatic(self):
        p1 = self.ready()
        p2 = self.ready()
        os.environ["MEDIA_MODEL"] = "fixture"
        with patch("media_replay.fixtures", return_value=[["test", "修图", "restore"]]):
            run = self.call(self.root + "/replay", {})["id"]
            self.deploy(0, 10, run)
            self.deploy(1, 100, run)
            with patch(
                "model_gateway.generate",
                side_effect=model_gateway.ModelError("offline"),
            ):
                for path in [p1, p1, p2]:
                    self.assertEqual(self.call(self.root)["effective"], 100)
                    self.call(path + "preview", {**self.brief, "text": "改善明暗"}, 409)
            result = self.call(self.root)
            self.assertEqual(result["history"][0][-1], "automatic")
            self.assertEqual(result["effective"], 0)
            self.deploy(3, 10, run, 409)

    def test_expiry_and_failures(self):
        run = self.call(self.root + "/replay", {})["id"]
        with service.database() as db, db:
            db.execute("UPDATE replay_runs SET created=0")
        self.deploy(0, 10, run, 409)
        with patch("media_replay.fixtures", return_value=[["test", "泛蓝", "ask"]]):
            report = self.call(self.root + "/replay", {})
            self.assertFalse(report["allowed"])
            self.deploy(0, 10, report["id"], 409)

    def test_rework_is_not_a_label(self):
        with service.database() as db, db:
            releases.add(db, 1, "abc", "quality", "restore")
            releases.add(db, 1, "abc", "quality", "restore")
            self.assertEqual(len(releases.corpus(db)), 52)
            self.assertEqual(len(releases.status(db)["cases"]), 1)

    def test_topic_and_conditions(self):
        for text, expected in [
            ("制作一条讲解白平衡的培训视频", "clip"),
            ("帮我做短片，标题是阴影", "clip"),
            ("色温是什么意思？", "ask"),
            ("修图后做视频，费用超过预算先问我", "ask"),
        ]:
            self.assertEqual(
                releases.planner.classify(text, "auto", [], candidate=True)[0], expected
            )

    def test_approved_department_miss_blocks_release(self):
        with service.database() as db, db:
            releases.add(db, 1, "ticket", "quality", "clip")
            db.commit()
            releases.review(db, 1, "帮我录一段无声竖屏展示", "clip")
            report = releases.replay(db)
            self.assertFalse(report["allowed"])
            self.assertRaises(ValueError, releases.rollout, db, 0, 10, report["id"])

    def test_pause_before_preview(self):
        path = self.ready()
        with patch("media_planning.classify") as classify:
            for text in [
                "暂缓制作视频，先等负责人回复",
                "这张图适合做短片吗？",
                "先等等，再修图",
            ]:
                self.call(path + "preview", {**self.brief, "text": text}, 409)
            classify.assert_not_called()
        self.assertFalse(self.call(path.rstrip("/"))["items"])
