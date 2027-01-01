import json, os, sqlite3, unittest
from unittest.mock import patch
from pathlib import Path
from fastapi import HTTPException
import project_alerts as a
import project_store, project_review, test_project_center
from verify_project_alerts import challenge
from verify_project_candidate import run, example


class Alerts(unittest.TestCase):
    def test_frozen(self):
        self.assertEqual(
            challenge(),
            [
                [r[k] for k in ("domain", "label", "premise", "claim")]
                for r in a.BASE["cases"]
            ],
        )
        self.assertEqual(
            run(), json.loads(Path("experiments/preview21/candidate.json").read_text())
        )
        self.assertNotEqual(a.fit(a.ANCHORS), a.fit(a.ANCHORS + [example]))
        self.assertEqual(run()["candidate"]["public"]["extra"], 2)

    def test_separation(self):
        for train, ev in [
            ([], []),
            ([example], [dict(example, premise=example["premise"] + "！")]),
            ([a.BASE["cases"][0]], []),
            ([example] * 501, []),
        ]:
            with self.assertRaises(HTTPException):
                a.build(train, ev)

    def test_canary_and_rollback_with_controlled_fixture(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.row_factory = sqlite3.Row
        db.executescript(project_store.DDL)
        evaluation = [
            dict(
                premise="入场前必须核验",
                claim="入场前无需核验",
                label="contradiction",
                predicted="neutral",
            ),
            dict(
                premise="周末开放",
                claim="附近有咖啡店",
                label="neutral",
                predicted="entailment",
            ),
        ]
        data = ([example], evaluation)
        # Explicit simulated passing gate, never substitute it in the published experiment.
        with (
            patch.object(a, "dataset", return_value=data),
            patch.object(a, "BASE", dict(cases=[a.BASE["cases"][1]])),
        ):

            def switch(seq, action, percent=0):
                return a.change(db, {}, "s", seq, action, percent)

            report = switch(0, "train")
            self.assertFalse(report["report"]["reasons"])
            for args in [(0, "canary", 10), (1, "canary", 95), (1, "train")]:
                with self.assertRaises(HTTPException):
                    switch(*args)
            self.assertEqual(switch(1, "canary", 20)["percent"], 20)

            def use(i):
                return a.apply(
                    db, {}, "s", str(i), example, dict(nli=dict(predicted="neutral"))
                )

            results = [use(i) for i in range(60)]
            self.assertEqual(results, [use(i) for i in range(60)])
            self.assertEqual({x["alert"]["flag"] for x in results}, {True, False})
            self.assertTrue(all(x["nli"]["predicted"] == "neutral" for x in results))
            with patch.object(a, "dataset", return_value=([], evaluation)):
                self.assertNotIn("alert", use(1))
                self.assertTrue(a.status(db, {}, "s")["stale"])
            self.assertEqual(switch(2, "rollback")["percent"], 0)
            self.assertNotIn("alert", use(1))
            self.assertEqual(a.latest(db, "other")["version"], 0)
            data[0].append(dict(example, claim="不洗也能冲泡"))
            self.assertEqual(switch(3, "train")["version"], 2)

    def test_metrics(self):
        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.row_factory = sqlite3.Row
        db.executescript(project_store.DDL)
        for i in range(2):
            project_review.log(
                db,
                "x",
                "s",
                dict(
                    state="partial",
                    alert=dict(seq=2, version=1, assigned=True, flag=True),
                ),
            )
        report = project_review.report(db, "s")
        self.assertEqual(report["manual_jobs"], 1)
        self.assertEqual(report["trials"][2]["flags"], 2)
        self.assertEqual(report["rated"], 0)


@unittest.skipUnless(os.getenv("PREVIEW_LABS"), "requires preview adapters")
class Approval(unittest.TestCase):
    def test_real_gate(self):
        c = test_project_center.Center()
        c.setUp()
        self.addCleanup(c.doCleanups)
        c.login(project="cafe-summer")
        path = "catalog/alert-model"
        self.assertEqual(c.get(path).status_code, 403)
        self.assertEqual(c.post(path, action="train", expected=0).status_code, 403)
        key = c.post("plan", text="制作咖啡培训短片", token="candidate-21").json()["id"]
        c.post(key + "/confirm")
        self.assertEqual(c.post(key + "/execute").status_code, 200)
        ids = []
        for text in (example["claim"], "可以直接冲泡不用清洗"):
            fields = dict(line=2, claim=text)
            with patch(
                "project_review.run",
                return_value=dict(state="partial", nli=dict(predicted="neutral")),
            ):
                review = c.post(key + "/model-review", **fields).json()["review_id"]
            ids.append(review)
            self.assertEqual(
                c.post(
                    key + "/corrections",
                    **fields,
                    review_id=review,
                    label="contradiction",
                ).status_code,
                200,
            )
        c.login("lead", "cafe-summer")
        self.assertEqual(c.post(path, action="train", expected=0).status_code, 409)
        self.assertEqual(
            c.post("catalog/corrections/" + ids[0], use="train").status_code, 200
        )
        self.assertEqual(
            c.post("catalog/corrections/" + ids[1], use="evaluation").status_code, 409
        )
        result = c.post(path, action="train", expected=0).json()
        self.assertEqual(result["report"]["public"], run()["candidate"]["public"])
        self.assertNotIn("weights", result["report"])
        self.assertEqual(
            c.post(path, action="canary", expected=1, percent=5).status_code, 409
        )
        c.login("lead")
        self.assertEqual(c.get(path).json()["version"], 0)
        c.login("lead", "cafe-summer")
        edit = dict(document="guide", expected=0, action="withdraw")
        sig = c.post("catalog/knowledge/preview", **edit).json()["confirmation"]
        self.assertEqual(
            c.post("catalog/knowledge/apply", **edit, confirmation=sig).status_code, 200
        )
        self.assertTrue(c.get(path).json()["stale"])
