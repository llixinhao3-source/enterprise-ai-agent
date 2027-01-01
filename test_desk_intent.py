import unittest
from unittest.mock import patch

import desk_intent
import runtime
import test_studio


class Desk(unittest.TestCase):
    setUp = test_studio.Studio.setUp
    call = test_studio.Studio.call

    def source(self, title, text):
        key = self.people[test_studio.SPACES[0]]["lead"]["admin"]
        r = self.client.post(
            "/library/support/sources",
            headers={"Authorization": "Bearer " + key},
            json={"title": title, "body": text, "department": True},
        )
        self.assertEqual(r.status_code, 200, r.text[:100])

    def test_read(self):
        question = {"text": "麻烦查一下会议室钥匙放在哪"}
        self.assertFalse(self.call("sam", "lookup", question)["hits"])
        self.source("场地手册", "会议室钥匙领取地点为一楼行政前台。")
        for text in (question["text"], "会议室钥匙在哪里？"):
            self.assertEqual(
                self.call("sam", "lookup", {"text": text})["hits"][0]["source"],
                "场地手册",
            )
        self.assertFalse(self.call("sam", "lookup", question, space=1)["hits"])
        self.assertFalse(self.call()["jobs"])

    def test_usage(self):
        month = self.call("sam", "usage")["month"]
        title = desk_intent.CONFIG["metricTitle"]
        self.source(title, f"{month},东厅,35,100\n{month},西厅,40,50")
        self.assertEqual(self.call("sam", "usage")["rate"], 50)
        self.assertIsNone(self.call("sam", "usage", space=1)["rate"])
        self.source(title, f"{month},西厅,20,50")
        self.call("sam", "usage", status=409)
        self.assertFalse(self.call()["jobs"])

    def test_rollback_and_split(self):
        forms = []
        for name in ["book", "notify"]:
            spec = desk_intent.CONFIG["templates"][name]
            self.call("lead", "publish", {"spec": spec, "revision": 0})
            forms.append(
                {
                    "key": spec["key"],
                    "revision": 1,
                    "values": {f["name"]: f["example"] for f in spec["fields"]},
                }
            )
        preview = " · ".join(
            [
                desk_intent.CONFIG["noticePrefix"],
                *forms[0]["values"].values(),
                *forms[1]["values"].values(),
            ]
        )
        body = {"items": forms, "preview": preview}
        self.call("sam", "bundle", {**body, "preview": "过期的草稿"}, 409)
        real = runtime.record_locked

        def fail(db, text, action, *args):
            if action == "note":
                raise ValueError("模拟第二单失败")
            return real(db, text, action, *args)

        with patch("runtime.record_locked", side_effect=fail):
            self.call("sam", "bundle", body, 409)
        self.assertFalse(self.call()["jobs"])
        a, b = self.call("sam", "bundle", body)["jobs"]
        self.assertIn(preview, self.call("sam")["jobs"][0]["text"])
        self.call("amy", "vote", {"job": a, "approved": True})
        self.call("bob", "vote", {"job": b, "approved": False})
        self.assertEqual(
            [x["status"] for x in self.call("sam")["jobs"]], ["rejected", "done"]
        )
        self.call("sam", "withdraw", {"job": a, "revision": 1, "approved": 0}, 409)

    def test_withdraw(self):
        self.call("lead", "publish", self.draft)
        job = self.call("sam", "submit", self.form)["job"]
        cancel = {"job": job, "revision": 1, "approved": 0}
        self.call("other", "withdraw", cancel, 409)
        self.call("amy", "withdraw", cancel, 403)
        self.call("amy", "vote", {"job": job, "approved": True})
        self.call("sam", "withdraw", cancel, 409)
        cancel["approved"] = 1
        self.call("sam", "withdraw", cancel)
        self.call("sam", "withdraw", cancel, 409)
        self.call("bob", "vote", {"job": job, "approved": True}, 409)
        self.assertEqual(self.call("sam")["jobs"][0]["status"], "withdrawn")
