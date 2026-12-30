import base64
import hashlib
import json
import os
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import production_worker
import service
from api import app


class ProductionTests(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(
            patch.dict(
                os.environ,
                TASK_DB=tmp + "/db",
                LOCAL_MODEL="",
                AGENT_RAG="tags",
                MEDIA_MODEL="",
                PRODUCTION_GOALS="clip,color",
            )
        )
        for k in list(os.environ):
            if k.startswith("WORKFLOW_"):
                del os.environ[k]
        self.check = self.enterContext(
            patch("production_worker.media_acceptance.inspect", return_value="")
        )
        self.client = self.enterContext(TestClient(app))
        self.base = "/jobs/1/production"
        self.raw = base64.b64decode(
            "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+X2ZkAAAAASUVORK5CYII="
        )
        self.body = {"text": base64.b64encode(self.raw).decode()}
        self.plan = {
            "goal": "clip",
            "caption": "培训通知",
            "digest": hashlib.sha256(self.raw).hexdigest(),
            "size": len(self.raw),
        }
        self.yes = {"approved": True}

    def call(self, path, body=None, status=200, key="alice", method=None):
        r = self.client.request(
            method or ("POST" if body else "GET"),
            path,
            json=body,
            headers={"Authorization": "Bearer " + key},
        )
        self.assertEqual(r.status_code, status, r.text[:180])
        return r.json()

    def ready(self):
        self.call("/jobs", {"scenario": "training", "text": "培训完成请归档"}, 201)
        self.call("/jobs/1/decision", self.yes, key="bob")
        self.path = self.base + "/" + self.call(self.base, self.plan)["id"]

    def submit(self):
        self.ready()
        self.call(self.path + "/decision", self.yes, key="bob")
        self.call(self.path + "/submit", self.body)

    def test_scope(self):
        os.environ["WORKFLOW_MEMBERS"] = json.dumps(
            {
                "org.ops": {
                    "a": {"submitter": "alice", "reviewer": "mine"},
                    "b": {"reviewer": "bob", "submitter": "other"},
                },
                "org.hr": {"a": {"submitter": "hr"}},
            }
        )
        self.ready()
        self.call(self.path + "/decision", self.yes, 409, "mine")
        self.call(self.base, status=409, key="hr")
        self.call(self.base, status=409, key="other")
        self.call(self.path + "/decision", self.yes, key="bob")
        self.call(self.path + "/submit", self.body, 409, "other")
        self.call("/production/summary", status=403)

    def test_approval(self):
        self.ready()
        self.call(self.base, self.plan, 409)
        self.call(self.base, {**self.plan, "goal": "restore"}, 409)
        self.call(self.path + "/submit", self.body, 409)
        self.call(self.path + "/decision", self.yes)
        self.call(
            self.path + "/submit",
            {"text": base64.b64encode(self.raw + b"!").decode()},
            409,
        )
        self.call(self.path + "/submit", self.body)
        self.call(self.path + "/submit", self.body, 409)

    def test_revoke(self):
        self.submit()
        os.environ["PRODUCTION_GOALS"] = ""
        with service.database() as db:
            self.assertFalse(production_worker.once(db))
            self.assertEqual(
                db.execute("SELECT state,source FROM productions").fetchone(),
                ("failed", None),
            )

    def test_retry(self):
        self.submit()
        with (
            service.database() as db,
            patch("production_worker.render", side_effect=[OSError(), b"result"]),
        ):
            self.assertTrue(production_worker.once(db))
            self.assertFalse(production_worker.once(db))
            with db:
                db.execute("UPDATE productions SET updated=0")
            self.assertTrue(production_worker.once(db))
            self.assertFalse(production_worker.once(db))
            self.assertIsNone(
                db.execute("SELECT source FROM productions").fetchone()[0]
            )
        self.assertEqual(self.client.get(self.path + "/output").content, b"result")
        self.call(self.path + "/feedback", {"adopted": False})
        self.call(self.path + "/feedback", {"adopted": True})
        self.call(self.path, method="DELETE")
        self.call(self.path + "/feedback", {"adopted": False}, 409)
        self.call(self.path + "/output", status=409)
        metrics = self.call("/production/summary")["media"][0]
        self.assertEqual((metrics["adopted"], metrics["rework"]), (1, 0))
        self.assertEqual(
            (
                metrics["completed"],
                metrics["available"],
                metrics["attempts"],
                metrics["unpriced"],
            ),
            (1, 0, 2, 1),
        )

    def test_uncertain(self):
        self.plan.update(goal="color", caption="")
        self.submit()
        with service.database() as db:

            def lost(*args):
                with db:
                    db.execute("UPDATE productions SET state='sending'")
                raise TimeoutError()

            with patch("production_worker.comfy", side_effect=lost):
                self.assertTrue(production_worker.once(db))
                self.assertFalse(production_worker.once(db))
            self.assertEqual(
                db.execute("SELECT state,source FROM productions").fetchone(),
                ("uncertain", None),
            )

    def brief(self):
        os.environ["PRODUCTION_GOALS"] = "restore,color,clip"
        self.call("/jobs", {"scenario": "training", "text": "培训完成请归档"}, 201)
        self.call("/jobs/1/decision", self.yes, key="bob")
        return {
            "text": "帮我修复这张商品图，再制作一条新品宣传视频。",
            "size": len(self.raw),
            "digest": self.plan["digest"],
        }

    def chain(self):
        brief = self.brief()
        preview = self.call(self.base + "/preview", brief)
        self.assertEqual([x["goal"] for x in preview["steps"]], ["restore", "clip"])
        self.assertEqual(self.call(self.base)["items"], [])
        payload = {**brief, "revision": preview["revision"]}
        self.call(self.base + "/confirm", {**payload, "caption": "改动"}, 409)
        result = self.call(self.base + "/confirm", payload)
        self.call(self.base + "/confirm", payload, 409)
        return [self.base + "/" + k for k in result["ids"]]

    def test_chain(self):
        first, second = self.chain()
        self.call(second + "/decision", self.yes, 409)
        self.call(first + "/decision", self.yes)
        self.call(first + "/submit", self.body)
        with (
            service.database() as db,
            patch("production_worker.comfy", return_value=b"corrected"),
        ):
            self.assertTrue(production_worker.once(db))
            self.assertFalse(production_worker.once(db))
        child = self.call(self.base)["items"][0]
        self.assertEqual(child["digest"], hashlib.sha256(b"corrected").hexdigest())
        self.assertEqual(child["state"], "pending")
        self.call(second + "/submit", self.body, 409)
        self.call(second + "/decision", self.yes)
        self.call(second + "/decision", self.yes, 409)
        with (
            service.database() as db,
            patch("production_worker.render", return_value=b"clip") as render,
        ):
            self.assertTrue(production_worker.once(db))
            render.assert_called_once_with(b"corrected", 1, "新品展示")
            self.assertFalse(production_worker.once(db))

    def test_block(self):
        first, second = self.chain()
        self.call(first + "/decision", {"approved": False})
        self.assertEqual(self.call(self.base)["items"][0]["state"], "blocked")
        self.call(second + "/decision", self.yes, 409)

    def test_retract(self):
        first, second = self.chain()
        self.call(first + "/decision", self.yes)
        self.call(first + "/submit", self.body)
        with (
            service.database() as db,
            patch("production_worker.comfy", return_value=b"corrected"),
        ):
            production_worker.once(db)
        self.call(second + "/decision", self.yes)
        self.call(first, method="DELETE")
        with service.database() as db:
            self.assertFalse(production_worker.once(db))
            self.assertEqual(
                db.execute(
                    "SELECT state,source FROM productions WHERE goal='clip'"
                ).fetchone(),
                ("blocked", None),
            )

    def test_clarify(self):
        brief = self.brief()
        for text in [
            "只修图不要视频",
            "校色还是修复",
            "发到朋友圈",
            "先做视频再修图",
            "帮忙处理一下",
        ]:
            self.call(self.base + "/preview", {**brief, "text": text}, 409)
        os.environ["PRODUCTION_GOALS"] = "restore"
        self.call(self.base + "/preview", brief, 409)
        self.assertEqual(self.call(self.base)["items"], [])

    def test_rollback(self):
        brief = self.brief()
        preview = self.call(self.base + "/preview", brief)
        with service.database() as db, db:
            db.executemany(
                "INSERT INTO productions(id,job,goal,state) VALUES(?,1,'color','deleted')",
                [(str(i),) for i in range(19)],
            )
        self.call(
            self.base + "/confirm", {**brief, "revision": preview["revision"]}, 409
        )
        self.assertEqual(len(self.call(self.base)["items"]), 19)

    def test_model_once(self):
        brief = {**self.brief(), "text": "这张照片太黑了", "mode": "auto"}
        os.environ["MEDIA_MODEL"] = "demo"
        with patch("model_gateway.generate", return_value="restore") as model:
            plan = self.call(self.base + "/preview", brief)
            self.assertEqual(plan["via"], "model")
            payload = {**brief, "revision": plan["revision"]}
            self.call(self.base + "/confirm", {**payload, "text": "其他"}, 409)
            self.call(self.base + "/confirm", payload)
            self.assertEqual(model.call_count, 1)

    def test_priority(self):
        brief = {**self.brief(), "text": "优化图片"}
        self.call(self.base + "/preview", brief, 409)
        for option, goal in [
            ("quality", "restore"),
            ("cost", "color"),
            ("speed", "color"),
        ]:
            plan = self.call(self.base + "/preview", {**brief, "priority": option})
            self.assertEqual(plan["steps"][0]["goal"], goal)
            self.assertIsNone(plan["estimated_fen"])
        self.call(self.base + "/preview", {**brief, "text": "用我的文案做视频"}, 409)

    def test_bad_output(self):
        first, second = self.chain()
        self.call(first + "/decision", self.yes)
        self.call(first + "/submit", self.body)
        self.check.return_value = "画面过暗"
        with (
            service.database() as db,
            patch("production_worker.comfy", return_value=b"black"),
        ):
            production_worker.once(db)
            self.assertFalse(production_worker.once(db))
        child, parent = self.call(self.base)["items"]
        self.assertEqual(
            (child["state"], parent["state"], parent["reason"]),
            ("blocked", "rework", "画面过暗"),
        )
        self.call(first + "/output", status=409)
        self.call(second + "/decision", self.yes, 409)
        self.assertEqual(
            self.call("/production/summary")["media"][0]["quality_holds"], 1
        )
        brief = {"text": "修图", "size": len(self.raw), "digest": self.plan["digest"]}
        preview = self.call(self.base + "/preview", brief)
        self.call(self.base + "/confirm", {**brief, "revision": preview["revision"]})

    def test_expired(self):
        brief = self.brief()
        rev = self.call(self.base + "/preview", brief)["revision"]
        with service.database() as db, db:
            db.execute("UPDATE media_previews SET expires=0")
        self.call(self.base + "/confirm", {**brief, "revision": rev}, 409)
