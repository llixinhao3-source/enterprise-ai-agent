"""Check recorded cases and current routing rules without requiring model weights."""

import json
import unittest

from eval_studio import ROOT, rules, summarize
from studio_search import shortlist


class Semantic(unittest.TestCase):
    def test_recorded_results(self):
        base = json.loads((ROOT / "cases.json").read_text())["cases"]
        held = json.loads((ROOT / "holdout.json").read_text())
        self.assertFalse({r[1] for r in base} & {r[1] for r in held})
        for file, cases in [("before.json", base), ("results.json", base + held)]:
            report = json.loads((ROOT / file).read_text())
            rows = report["rows"]
            self.assertEqual(
                [[r["kind"], r["text"], r["expected"]] for r in rows], cases
            )
            self.assertEqual(summarize(rows), report["metrics"])
            for values in report["metrics"].values():
                self.assertEqual(
                    values["correct"] + values["miss"] + values["wrong"], len(cases)
                )
        for item, rule in zip(rows, rules(), strict=True):
            self.assertEqual(item["rules"]["key"], rule["key"])
            if rule["stop"]:
                self.assertEqual(item["hybrid"], item["rules"])

    def test_shortlist(self):
        self.assertFalse(shortlist([(0, 0.54)]))
        self.assertFalse(shortlist([(0, 0.72), (1, 0.7)]))
        self.assertEqual(shortlist([(2, 0.78), (0, 0.45), (1, 0.16)]), [2, 0])
