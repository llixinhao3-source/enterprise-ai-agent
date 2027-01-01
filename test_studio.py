import json
import os
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from api import app
from verify_reliability import SPACES, isolated


class Studio(unittest.TestCase):
    def setUp(self):
        self.people = self.enterContext(isolated())
        self.client = self.enterContext(TestClient(app))
        self.spec = json.loads(Path("business/studio_example.json").read_text())
        self.spec["submitter"] = "sam"
        self.draft = {"spec": self.spec, "revision": 0}
        self.form = {
            "key": self.spec["key"],
            "revision": 1,
            "values": {f["name"]: f["example"] for f in self.spec["fields"]},
        }

    def call(self, who="lead", action="", body=None, status=200, space=0):
        token = next(iter(self.people[SPACES[space]][who].values()))
        r = self.client.request(
            "PUT" if body is not None else "GET",
            "/studio" + ("/" + action if action else ""),
            headers={"Authorization": "Bearer " + token},
            json=body,
        )
        self.assertEqual(r.status_code, status, r.text[:400])
        return r.json()

    def test_lifecycle(self):
        report = self.call("lead", "preview", self.draft)
        self.assertTrue(report["passed"])
        self.assertEqual(len(report["tests"]), 11)
        self.call("lead", "publish", self.draft)
        self.call("lead", "publish", self.draft, 409)
        self.assertFalse(self.call(space=1)["versions"])
        self.call("other", "submit", self.form, 409)
        self.call("sam", "publish", self.draft, 403)
        self.call("sam", "submit", dict(self.form, values={}), 409)
        job = self.call("sam", "submit", self.form)["job"]
        self.assertFalse(self.call("other")["jobs"])
        self.spec.update(tool="note", approvals=1, risk="normal")
        self.call("lead", "publish", dict(self.draft, revision=1))
        self.call("sam", "submit", self.form, 409)
        second = self.call("sam", "submit", dict(self.form, revision=2))["job"]
        restore = {"key": self.spec["key"], "revision": 2, "source": 1}
        self.assertEqual(self.call("lead", "restore", restore)["revision"], 3)
        self.call("lead", "restore", restore, 409)
        self.assertEqual(self.call()["versions"][0]["spec"]["tool"], "ticket")
        vote = {"job": job, "approved": True}
        self.assertEqual(self.call("amy", "vote", vote)["status"], "pending")
        self.call("amy", "vote", vote, 409)
        done = self.call("bob", "vote", vote)
        self.assertEqual(done["status"], "done", str(done)[:600])
        self.assertEqual(done["context"]["studio"]["revision"], 1)
        self.assertEqual(done["steps"][0][0], "ticket")
        old = self.call("amy", "vote", dict(vote, job=second))
        self.assertEqual(old["status"], "done")
        self.assertEqual(old["steps"][0][0], "note")

    def test_invalid(self):
        for change in [
            {"approvals": 1},
            {"submitter": "missing"},
            {"model": "missing"},
            {"fields": [self.spec["fields"][0]] * 2},
        ]:
            self.call(
                "lead", "publish", dict(self.draft, spec={**self.spec, **change}), 409
            )
        for f in self.spec["fields"][1:]:
            f["example"] = "2030-02-30"
            self.call("lead", "publish", self.draft, 409)
            f["example"] = "2030-10-12"
        self.assertFalse(self.call()["versions"])

    def test_model(self):
        self.spec["model"] = "local"
        with patch.dict(
            os.environ,
            MODEL_ROUTES='{"local":[{"protocol":"ollama","model":"qwen2.5:3b"}]}',
        ):
            self.call("lead", "publish", self.draft)
            with patch(
                "service.metered", return_value={"choice": "需复核", "usage": []}
            ) as model:
                self.call("sam", "submit", self.form, 409)
                self.assertEqual(
                    model.call_args.args[1]["studio_review"]["制度"],
                    self.spec["policy"],
                )
                self.assertFalse(self.call()["jobs"])

    def test_suggestions_are_scoped_and_read_only(self):
        self.call("lead", "publish", self.draft)
        body = {"text": "帮我申请观测"}
        self.call("sam", "suggest", body, 409)
        with (
            patch.dict(
                os.environ,
                STUDIO_ROUTER="local",
                MODEL_ROUTES='{"local":[{"protocol":"ollama","model":"qwen2.5:3b"}]}',
            ),
            patch("service.metered", return_value={"choice": "1"}) as model,
        ):
            self.call("amy", "suggest", body, 403)
            self.call("other", "suggest", body, 409)
            self.call("sam", "suggest", body, 409, space=1)
            model.assert_not_called()
            self.assertEqual(
                self.call("sam", "suggest", body)["candidate"],
                {"key": self.spec["key"], "revision": 1},
            )
            self.assertNotIn("policy", str(model.call_args))
            model.return_value = {"choice": "0"}
            self.assertIsNone(self.call("sam", "suggest", body)["candidate"])
            self.assertFalse(self.call()["jobs"])

    def test_vocabulary_and_consensus(self):
        self.spec.update(
            aliases=["观星预约"],
            terms=["望远镜"],
            phrases=["想去看星星"],
            exclusions=["报修"],
        )
        self.call("lead", "publish", self.draft)
        self.assertEqual(self.call("sam")["versions"][0]["spec"]["terms"], ["望远镜"])
        with (
            patch.dict(
                os.environ,
                STUDIO_BGE_DIR="local",
                STUDIO_ROUTER="local",
                MODEL_ROUTES='{"local":[{"protocol":"ollama","model":"qwen2.5:3b"}]}',
            ),
            patch("studio_search.rank") as rank,
            patch("service.metered") as model,
        ):
            self.assertIsNone(
                self.call("sam", "suggest", {"text": "报修望远镜"})["candidate"]
            )
            rank.assert_not_called()
            rank.return_value = ([(0, 0.4)], 12)
            body = {"text": "我想观测天空"}
            self.assertIsNone(self.call("sam", "suggest", body)["candidate"])
            model.assert_not_called()
            rank.return_value = ([(0, 0.9)], 12)
            model.return_value = {"choice": "1"}
            self.assertEqual(
                self.call("sam", "suggest", body)["candidate"]["revision"], 1
            )
            self.spec.update(key="room", title="会议室预约")
            self.call("lead", "publish", self.draft)
            rank.return_value = ([(1, 0.9), (0, 0.87)], 12)
            self.assertIsNone(self.call("sam", "suggest", body)["candidate"])
            self.assertEqual(model.call_count, 1)
            rank.return_value = ([(1, 0.9), (0, 0.5)], 12)
            model.return_value = {"choice": "2"}
            self.assertIsNone(self.call("sam", "suggest", body)["candidate"])
            self.assertFalse(self.call()["jobs"])
