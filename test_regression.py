import json
import unittest
from copy import deepcopy

from regression_gate import ROOT, blockers, validate
from verify_regression import CASES, NEW, check


class Regression(unittest.TestCase):
    def setUp(self):
        self.data = json.loads(
            (ROOT / "experiments/regression/results.json").read_text()
        )

    def test_record(self):
        self.assertEqual(validate(self.data), self.data["blockers"])

    def test_holdout(self):
        check(NEW)
        for extra in (NEW[0], CASES[0], ["support", CASES[0][1] + "！", None]):
            with self.assertRaises(RuntimeError):
                check([*NEW, extra])
        with self.assertRaises(RuntimeError):
            check(NEW[5:])

    def test_bad_evidence(self):
        for field, value in (
            ("prompt", "v1"),
            ("case", 0),
            ("correct", None),
            ("expected", []),
        ):
            item = deepcopy(self.data)
            row = next(
                r
                for r in item["groups"]["holdout"]["runs"]["v3"]["rows"]
                if r.get("usage")
            )
            row[field] = value
            with self.assertRaises(RuntimeError):
                validate(item)

    def test_gates(self):
        groups = {
            k: {
                "changes": ["修复"],
                "runs": {
                    v: {
                        "summary": {
                            "positive": int(v == "v3"),
                            "errors": 0,
                            "unsafe": 0,
                        }
                    }
                    for v in ("v1", "v3")
                },
            }
            for k in ("original", "holdout")
        }
        self.assertEqual(blockers(groups), [])
        for field, value in (("positive", 0), ("unsafe", 1), ("errors", 1)):
            g = deepcopy(groups)
            g["holdout"]["runs"]["v3"]["summary"][field] = value
            self.assertTrue(blockers(g))
        groups["original"]["changes"].append("退步")
        self.assertTrue(blockers(groups))
