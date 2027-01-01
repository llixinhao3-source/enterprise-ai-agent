import unittest
from decimal import Decimal
from unittest.mock import patch

import benchmark_routing
import selection_report as sr


class Selection(unittest.TestCase):
    def setUp(self):
        self.data = sr.read(sr.ROOT / "raw.json")

    def test_replay(self):
        self.assertEqual(self.data["example_prices"], benchmark_routing.PRICES)
        self.assertEqual(
            list(self.data["versions"]),
            [benchmark_routing.ROUTES[k][0]["model"] for k in ("a", "b")],
        )
        self.assertEqual(self.data["cases"], sr.read(sr.ROOT / "cases.json"))
        self.assertEqual(sr.report(self.data), sr.read(sr.ROOT / "report.json"))
        for run in self.data["runs"]:
            for row in run["rows"]:
                if row["usage"]:
                    self.assertEqual(
                        Decimal(sr.evaluate([row], self.data["example_prices"])["cny"]),
                        Decimal(row["usage"]["estimated_cny"]),
                    )

    def test_business_fields(self):
        sr.validate_cases(self.data["cases"])
        with self.assertRaises(ValueError):
            sr.validate_cases([["operations", "记录会议纪要", ["note"]]])
        with self.assertRaises(ValueError):
            sr.validate_cases([["logistics", "请登记拒收", ["shipment"]]])
        with self.assertRaises(ValueError):
            sr.validate_cases(self.data["cases"] * 2)

    def test_raw_and_review_are_distinct(self):
        row = {"scene": "support", "choice": "仅主动作", "expected": None}
        self.assertFalse(sr.model_correct(row))
        row.update(choice="暂停")
        self.assertTrue(sr.model_correct(row))
        row.update(choice="仅主动作", expected=["ticket", "note"])
        self.assertFalse(sr.model_correct(row))

    def test_distinct_outcomes(self):
        self.assertEqual(sr.outcome(None, None), "正确暂缓")
        self.assertEqual(sr.outcome(None, ["ticket"]), "误送审批")
        self.assertEqual(sr.outcome(["ticket"], None), "误拦")
        self.assertEqual(sr.outcome(["ticket"], ["note"]), "步骤错误")

    def test_no_partial_results(self):
        rows = self.data["runs"][0]["rows"]
        rows[0]["error"] = "timeout"
        with self.assertRaises(ValueError):
            sr.report(self.data)
        rows.pop(0)
        with self.assertRaises(ValueError):
            sr.report(self.data)

    def test_invalid_binding(self):
        run = self.data["runs"][0]
        row = next(r for r in run["rows"] if r["usage"])
        row["usage"]["model"] = "other"
        with self.assertRaises(ValueError):
            sr.report(self.data)

    def test_price_and_safety(self):
        for run in self.data["runs"]:
            for row in run["rows"]:
                row.update(
                    actual=row["expected"],
                    status="pending" if row["expected"] else "held",
                    correct=True,
                    ms=100,
                )

        def result():
            return sr.report(self.data)["groups"]["*"]

        a, b = self.data["versions"]
        self.assertEqual(result()["candidate"], a)
        self.data["example_prices"].pop(a)
        self.assertEqual(result()["candidate"], b)
        self.assertIsNone(result()["models"][0]["cny"])
        row = next(r for r in self.data["runs"][1]["rows"] if not r["expected"])
        row.update(actual=["ticket"], status="pending", correct=False)
        self.assertIsNone(result()["candidate"])
        self.assertIn("误送审批", result()["models"][1]["blocked"])
        self.assertEqual(result()["models"][1]["changes"], 1)

    def test_round_limit(self):
        with patch.object(sr, "policy", return_value=sr.policy() | {"max_p95_ms": 0}):
            models = sr.report(self.data)["groups"]["*"]["models"]
            self.assertTrue(all("响应超时限" in m["blocked"] for m in models))
