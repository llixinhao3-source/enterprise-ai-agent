import json
import unittest
from copy import deepcopy

import decisions
import demo_industries
import governance
import handover
import service
import strategy
from build_industries import PROFILES, ROOT, compile_profiles


class Industries(unittest.TestCase):
    def test_approved_config_stays_in_sync(self):
        for key, data in compile_profiles(PROFILES).items():
            self.assertEqual(data, json.loads((ROOT / (key + ".json")).read_text()))
        for key, p in PROFILES.items():
            self.assertEqual(governance.POLICY["scenarios"][key], p["approvals"])
            self.assertTrue(
                all(x["ok"] for x in handover.preview(key, [p["extra"][0]]))
            )
            self.assertEqual(strategy.recommendations(key)["options"], [])
            self.assertIsNone(strategy.recommendations(key)["pick"])

    def test_invalid_bindings(self):
        for k, v in [
            ("tool", "wire_transfer"),
            ("approvals", 0),
            ("patterns", ["never_matches"]),
        ]:
            areas = deepcopy(PROFILES)
            areas["spend"][k] = v
            with self.assertRaises(ValueError):
                compile_profiles(areas)
        with self.assertRaises(ValueError):
            compile_profiles({**PROFILES, "support": PROFILES["returns"]})

    def test_fields_and_scope(self):
        for key in PROFILES:
            policy = service.SCENARIOS[key]
            for text, actions in policy["evaluation"]:
                intent = decisions.interpret(key, policy, text)
                self.assertEqual(intent["intent"] == "request", bool(actions), text)
                if actions:
                    self.assertEqual([policy["tool"], *intent["extras"]], actions)
        for amount in ["0", "-50", "10.555", "320元，金额：640"]:
            text = PROFILES["spend"]["request"].replace("320", amount)
            self.assertNotEqual(
                decisions.interpret("spend", service.SCENARIOS["spend"], text)[
                    "intent"
                ],
                "request",
            )
        self.assertEqual(
            decisions.interpret("support", service.SCENARIOS["support"], "请采购电脑")[
                "intent"
            ],
            "pause",
        )

    def test_named_http_workflows(self):
        fixture = ROOT.parent / "experiments/industries/workflows.json"
        self.assertEqual(demo_industries.run(), json.loads(fixture.read_text()))
