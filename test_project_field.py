from pathlib import Path
import unittest, json
from project_field_html import page


class DeliveryReport(unittest.TestCase):
    def setUp(self):
        self.d = json.loads(Path("experiments/preview18/report.json").read_text())

    def test_pipeline(self):
        d = self.d
        self.assertEqual(
            d["case"], json.loads(Path("business/field_review.json").read_text())
        )
        self.assertEqual(d["nli"]["predicted"], "contradiction")
        self.assertEqual(d["inputs"]["video"], d["quality"]["sha256"])
        self.assertEqual(d["inputs"]["video"], d["captions"]["sha256"])
        self.assertEqual(d["inputs"]["photo"], d["registration"]["candidate"])
        self.assertTrue(d["quality"]["ok"])
        self.assertEqual(
            [x["status"] for x in d["captions"]["shots"]],
            ["subject_match", "mismatch", "review_copy"],
        )
        x, y, r, b = d["registration"]["regions"][0]["box"]
        self.assertTrue(x <= 307 < r and y <= 207 < b)

    def test_page(self):
        d = self.d
        d["case"]["claim"] = "<em>示例</em>"
        html = page(d, ["eA=="] * 3, ["eA=="] * 2)
        self.assertIn("&lt;em&gt;", html)
        self.assertEqual(html.count("<img "), 5)
        self.assertIn("主体错配", html)
        self.assertIn("核对文案", html)
        d["registration"] = dict(state="manual_review")
        self.assertIn("配准可信度不足", page(d, ["eA=="] * 3))
