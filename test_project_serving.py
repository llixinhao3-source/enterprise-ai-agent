import json, os, subprocess, sys, unittest
from unittest.mock import patch
from pathlib import Path
from project_inference import Service
from verify_project_independent import cases, summary


class Serving(unittest.TestCase):
    def test_control(self):
        service = Service()
        self.addCleanup(service.close)
        with patch.dict(os.environ, PREVIEW_NLI="", PREVIEW_CLIP=""):
            self.assertEqual(service.call({})["state"], "disabled")
        with service.lock:
            self.assertEqual(service.call({})["state"], "busy")
        with patch.dict(
            os.environ,
            PREVIEW_NLI="missing",
            PREVIEW_REVIEW_PYTHON="missing-executable-19",
        ):
            self.assertEqual(service.call({})["state"], "unavailable")

    def test_timeout_recovery(self):
        s = Service()
        self.addCleanup(s.close)

        def worker(code):
            return subprocess.Popen(
                [sys.executable, "-u", "-c", code],
                text=True,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
            )

        with patch.dict(os.environ, PREVIEW_NLI="test"):
            with patch.object(
                s, "_spawn", side_effect=lambda: worker("import time;time.sleep(10)")
            ):
                self.assertEqual(s.call({}, 0.15)["state"], "timeout")
                self.assertIsNone(s.proc)
            with patch.object(
                s,
                "_spawn",
                side_effect=lambda: worker(
                    'import sys,json\nfor line in sys.stdin:print(json.dumps({"errors":["nli"]}))'
                ),
            ):
                a, b = s.call({}), s.call({})
                self.assertTrue(a["cold"])
                self.assertFalse(b["cold"])
                self.assertEqual(b["state"], "partial")

    def test_offline(self):
        data = json.loads(Path("experiments/preview19/nli.json").read_text())
        rows = data["cases"]
        self.assertEqual(
            cases(),
            [
                [r[k] for k in ("industry", "expected", "premise", "hypothesis")]
                for r in rows
            ],
        )
        self.assertEqual(data["summary"], summary(rows))
        self.assertEqual(
            summary(rows)["overall"],
            dict(total=36, correct=26, missed_conflict=3, false_support=0),
        )
        self.assertEqual(len(set((a, b) for _, _, a, b in cases())), 36)


class Outcomes(unittest.TestCase):
    def test_window_and_feedback(self):
        import sqlite3, project_review, project_store

        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.row_factory = sqlite3.Row
        db.executescript(project_store.DDL)

        def record(job, at, state="ready"):
            with patch("project_review.time.time", return_value=at):
                project_review.log(
                    db,
                    job,
                    "s",
                    dict(
                        state=state,
                        cold=False,
                        latency_ms=120,
                        timings=dict(nli=20, registration=10, captions=90),
                    ),
                )

        for i in range(110):
            record(str(i), i, "busy")
        record("a", 120)
        record("a", 130)
        record("b", 140)
        record("c", 150)
        record("d", 160)
        for job, kind, at in [
            ("a", "source", 125),
            ("b", "accepted", 121),
            ("c", "accepted", 166),
        ]:
            db.execute(
                "INSERT INTO feedback(job,category,at) VALUES(?,?,?)", (job, kind, at)
            )
        d = project_review.report(db, "s")
        self.assertEqual(d["feedback"], dict(rework=1, prior=1, accepted=1, pending=1))
        self.assertEqual((d["jobs"], d["total"], d["states"]["busy"]), (4, 100, 95))
        self.assertEqual(project_review.report(db, "other")["total"], 0)

    def test_real_partial(self):
        import tempfile

        s = Service()
        self.addCleanup(s.close)
        with (
            tempfile.TemporaryDirectory() as root,
            patch.dict(
                os.environ,
                PREVIEW_LABS=root,
                PREVIEW_CLIP="",
                PREVIEW_NLI=root,
                PREVIEW_REVIEW_PYTHON=sys.executable,
            ),
        ):
            d = s.call(dict(folder=root, claim="待核", premise="原句", lines=[]))
            self.assertEqual(d["state"], "unavailable")
            self.assertEqual(len(d["errors"]), 3)
