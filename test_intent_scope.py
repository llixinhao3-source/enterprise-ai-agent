import unittest

import decisions
import service
import triage
from verify_intent import CASES, OLD

POLICY = service.SCENARIOS["returns"]
CONFIG = {"enabled": True, "revision": 1, "direct": ["提交", "发起"], "pause": []}


class ScopeTests(unittest.TestCase):
    def test_plans(self):
        for scene, text, actions in CASES + OLD:
            if scene != "returns":
                continue
            with self.subTest(text=text):
                intent = decisions.interpret(scene, POLICY, text)
                path = triage.route(CONFIG, text, intent, True)["path"]
                if not actions:
                    self.assertIn(path, ["stop", "ask"])
                    continue
                self.assertEqual(path, "rules")
                self.assertEqual(["ticket", *intent["extras"]], actions)

    def test_vetoes_and_model_precedence(self):
        text = POLICY["example"] + "另存售后笔记。"
        intent = decisions.interpret("returns", POLICY, text)
        for changes, path in [
            ({"pause": ["尺码不合"]}, "stop"),
            ({"complex": True}, "model"),
            ({"enabled": False}, "model"),
        ]:
            self.assertEqual(
                triage.route({**CONFIG, **changes}, text, intent, True)["path"], path
            )
        self.assertEqual(triage.route(CONFIG, text, intent, False)["path"], "stop")
        data = {"scenario": "returns", "text": text, "policy": POLICY}
        for actions in [["ticket"], ["note", "ticket"], ["ticket", "note", "note"]]:
            self.assertFalse(decisions.audit(dict(data, actions=actions))["pass"])

    def test_unknown_or_conflicting_language(self):
        for reason in [
            "尺码不合请勿发起",
            "尺码不合，别发起",
            "尺码不合，不要另存笔记",
            "做工不佳",
            "尺码不合，未授权",
            "颜色不符，停止办理",
        ]:
            text = POLICY["example"].replace("尺码不合", reason)
            self.assertEqual(
                decisions.interpret("returns", POLICY, text)["intent"], "pause", text
            )

    def test_non_scoped_model_signals(self):
        text = POLICY["example"] + "但是另存笔记。"
        intent = decisions.interpret("returns", POLICY, text)
        self.assertEqual(triage.route(CONFIG, text, intent, True)["path"], "model")
