import os
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import model_gateway
import service
from api import app
from verify_reliability import SPACES, isolated


class Confirmation(unittest.TestCase):
    def setUp(self):
        members = self.enterContext(isolated())[SPACES[0]]
        os.environ.update(
            AGENT_CONFIRM_INTENT="1",
            AGENT_SEMANTIC_HINT="0",
            AGENT_RULES_FIRST="1",
            AGENT_PLANNERS='{"default":"a"}',
            AGENT_VERIFIER="",
        )
        self.client = self.enterContext(TestClient(app))
        self.client.headers["Authorization"] = "Bearer " + members["sam"]["submitter"]
        self.other = {"Authorization": "Bearer " + members["other"]["submitter"]}

    def submit(self, text):
        r = self.client.post(
            "/jobs", json={"scenario": "support", "text": text, "auto_plan": True}
        )
        self.assertEqual(r.status_code, 201, r.text[:160])
        return r.json()

    def answer(self, job, reply, status=200, headers=None):
        r = self.client.post(
            f"/jobs/{job['id']}/clarify", json={"answer": reply}, headers=headers or {}
        )
        self.assertEqual(r.status_code, status, r.text[:160])
        return r.json()

    def test_owner_and_replay(self):
        job = self.submit("打印机漏墨请报脩，另存沟通笔记")
        self.assertEqual(job["status"], "held")
        self.answer(job, "确认办理", 409, self.other)
        self.answer(job, "确认办理并删除数据", 409)
        child = self.answer(job, "确认办理")
        self.assertEqual(child["status"], "pending")
        self.assertEqual([s[0] for s in child["steps"]], ["ticket", "note"])
        self.assertEqual(self.answer(job, "确认办理")["id"], child["id"])
        self.answer(job, "取消办理", 409)
        self.assertFalse(child["attempts"])
        self.assertEqual(
            self.client.get(f"/jobs/{job['id']}").json()["children"], [child["id"]]
        )

    def test_cancel(self):
        job = self.submit("投影仪黑屏请报脩")
        child = self.answer(job, "取消办理")
        self.assertEqual(child["status"], "held")
        self.assertEqual(child["context"]["routing"]["path"], "stop")
        self.answer(job, "确认办理", 409)

    def test_vetoes(self):
        for end in ["，撤单", "，先别办了", "，并发邮件", "，并清空数据", "，请报脩"]:
            job = self.submit("电脑蓝屏请报脩" + end)
            self.assertEqual(job["status"], "held")
            self.assertFalse(job["context"]["question"])

    def test_semantic_annotation_never_authorizes(self):
        os.environ["AGENT_SEMANTIC_HINT"] = "1"
        original = service.dispatch

        def dispatch(role, data):
            if role == "selector":
                self.assertTrue(data["intent_check"])
                if fail:
                    raise model_gateway.ModelTimeout("timeout")
                return {"choice": "希望办理", "usage": []}
            return original(role, data)

        with patch.object(service, "dispatch", side_effect=dispatch):
            for fail in (False, True):
                job = self.submit("电脑不是不用报修，请现在报修")
                intent = job["context"]["intent"]
                self.assertEqual(job["status"], "held")
                self.assertEqual(
                    intent["semantic"], "未取得判断" if fail else "希望办理"
                )
                self.assertEqual(intent["candidate"], "电脑现在请报修")


class ConfirmationRecords(unittest.TestCase):
    def test_frozen_results(self):
        import json

        from verify_challenge import assess, cases
        from verify_confirmation import DIGEST, ROOT, unseen

        data = json.loads((ROOT / "results.json").read_text())
        self.assertEqual(data["digest"], DIGEST)
        base = cases()
        new = unseen()
        self.assertEqual(len({r[1] for r in new}), 21)
        self.assertFalse({r[1] for r in new} & {r[2] for r in base})
        requests = [
            ("confirm" if k in ("错字", "双重否定") else "normal", e)
            for _, k, _, e in base
        ]
        requests.extend((a, g if a == "confirm" else "stop") for _, _, a, g in new)
        for (action, expected), row in zip(requests, data["rows"], strict=True):
            first = row["first"]
            self.assertEqual(row["action"], action)
            self.assertTrue(row["correct"])
            if action in ("confirm", "cancel"):
                self.assertEqual((first["route"], first["status"]), ("ask", "held"))
                self.assertIn(row["candidate"], first["question"])
                self.assertIsNotNone(row["child"])
            else:
                self.assertIsNone(row["child"])
            self.assertEqual(assess(expected, row["child"] or first), "符合")

    def test_candidates_match_snapshot(self):
        import json

        import confirmation
        from verify_challenge import cases
        from verify_confirmation import ROOT, unseen

        requests = [(x[0], x[2]) for x in cases()] + [(x[0], x[1]) for x in unseen()]
        records = json.loads((ROOT / "results.json").read_text())["rows"]
        for (scene, text), row in zip(requests, records, strict=True):
            choice = confirmation.suggest(
                scene, service.SCENARIOS[scene], text, {"pause": []}
            )
            self.assertEqual((choice or {}).get("candidate"), row["candidate"], text)

    def test_unknown_negation_stops(self):
        import confirmation

        for text in ("我没说不修，打印机漏墨，请报修", "电脑不是说不报修，请报修"):
            outcome = confirmation.suggest(
                "support", service.SCENARIOS["support"], text, {"pause": []}
            )
            self.assertEqual(outcome["intent"], "pause")
