import hashlib, json, os, unittest
from pathlib import Path
import project_scope_eval as ev
from project_bounds22 import violation
from train_project_scope22 import training

folder = Path("experiments/preview22")


def read(name):
    return json.loads((folder / (name + ".json")).read_text())


class Transfer(unittest.TestCase):
    def test_frozen(self):
        for line in (folder / "bounds.sha256").read_text().splitlines():
            sha, path = line.split()
            self.assertEqual(hashlib.sha256(Path(path).read_bytes()).hexdigest(), sha)
        seen = set()
        for extra, count in [(False, 15), (True, 10)]:
            rows = list(ev.cases(extra))
            self.assertEqual(len(rows), 4 * count)
            originals = {r["premise"] for r in rows}
            self.assertEqual(len(originals), count)
            self.assertFalse(seen & originals)
            seen.update(originals)
            self.assertEqual(sum(r["kind"] == "范围改变" for r in rows), count)

    @unittest.skipUnless(os.getenv("PREVIEW_LABS"), "requires pinned corpus")
    def test_training(self):
        rows = training(os.environ["PREVIEW_LABS"])
        self.assertEqual(
            hashlib.sha256(json.dumps(rows).encode()).hexdigest(),
            read("fit")["train_sha"],
        )
        self.assertFalse(
            {x for _, a, b in rows for x in [a, b]}
            & {
                r[k]
                for group in [False, True]
                for r in ev.cases(group)
                for k in ["premise", "claim"]
            }
        )

    def test_artifacts(self):
        data = ev.report(read("base"), read("fit"))
        data["bounds"] = ev.bounds_report(read("bounds"), True)
        self.assertEqual(data, read("comparison"))
        self.assertEqual(
            ev.embed(Path("platform/review-cost.template.html").read_text(), data),
            Path("public-demo/review-cost.html").read_text(),
        )
        self.assertEqual(data["summary"]["tuned"]["misses"], 4)
        self.assertEqual(data["bounds"]["summary"]["bound"]["hits"], 6)
        for run in read("fit")["runs"]:
            self.assertEqual(run["max_delta"] > 0, run["depth"] > 0)

    def test_reject_misalignment(self):
        b = read("base")
        b["rows"].reverse()
        with self.assertRaises(ValueError):
            ev.report(b, read("fit"))
        f = read("fit")
        f["runs"].pop()
        with self.assertRaises(ValueError):
            ev.report(read("base"), f)

    def test_boundary(self):
        a = "每次最多领取十张卡片"
        self.assertTrue(violation(a, "每次可以领取11张卡片"))
        for b in [
            "每次可以领取10张卡片",
            "每次不可以领取11张卡片",
            "每次可以领取11张贴纸",
            "每次可以领取11套卡片",
            "每天可以领取11张卡片",
            "每次可以领取10.5张卡片",
            "每次可以领取11至12张卡片",
        ]:
            self.assertFalse(violation(a, b), b)
        self.assertTrue(violation("电池至少充电30分钟", "电池只需充电二十分钟"))

    def test_cost(self):
        counts = read("comparison")["summary"]["base"]
        self.assertEqual(ev.calculate(counts, 6, 60, 100, 20), 690)
        self.assertEqual(ev.calculate(counts, 6, 60, 0, 20), 190)
        for x in [-1, float("inf"), float("nan")]:
            with self.assertRaises(ValueError):
                ev.calculate(counts, 6, 60, x, 20)
