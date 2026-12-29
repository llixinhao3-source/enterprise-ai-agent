import unittest
import tempfile
import runtime as r
from unittest.mock import patch


class Tests(unittest.TestCase):
    def test_restart(self):
        with tempfile.NamedTemporaryFile() as f:
            db = r.connect(f.name)
            job = r.submit(db, "demo", action="note")
            db.close()
            db = r.connect(f.name)
            r.decide(db, job, True)
            with self.assertRaises(ValueError):
                r.decide(db, job, True)
            self.assertEqual(r.report(db, "")["notes"], 1)
            db.close()

    def test_review(self):
        db = r.connect(":memory:")
        with patch.object(r, "infer", side_effect=["ticket", "hold"]):
            job = r.submit(db, "demo", "mock")
        with self.assertRaises(ValueError):
            r.decide(db, job, True)

    def test_rollback(self):
        db = r.connect(":memory:")
        job = r.submit(db, "demo", action="ticket")
        def fail(db, text):
            r.ticket(db, text)
            raise RuntimeError()
        with patch.dict(r.TOOLS, ticket=("demo", fail)), self.assertRaises(RuntimeError):
            r.decide(db, job, True)
        self.assertEqual(r.report(db, "")["tickets"], 0)
        r.decide(db, job, False)
        self.assertEqual(r.report(db, "")["tickets"], 0)
