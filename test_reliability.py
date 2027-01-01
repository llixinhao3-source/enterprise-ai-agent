"""Regression checks for competing queue workers. Only disposable SQLite stores."""

import os
import sqlite3
import unittest
from unittest.mock import patch

import jobqueue as q
from verify_reliability import distribution, isolated, run


class Reliability(unittest.TestCase):
    def setUp(self):
        self.enterContext(isolated())
        q.init()

    def test_ready_queue_does_not_request_another_writer_lock(self):
        with patch.object(
            q, "transaction", side_effect=AssertionError("second writer")
        ):
            q.init()

    def test_missing_index_rebuilt_without_losing_jobs(self):
        key = q.enqueue({"text": "fixture"})["id"]
        with q.transaction() as sql:
            sql("DROP INDEX proposal_open_by_age")
        q.init()
        self.assertEqual(q.status(key)["state"], "queued")
        with sqlite3.connect(os.environ["TASK_DB"] + ".queue.db") as db:
            self.assertTrue(
                db.execute(
                    "SELECT 1 FROM sqlite_master WHERE name='proposal_open_by_age'"
                ).fetchone()
            )

    def test_interrupted_claim_cannot_overwrite_new_owner(self):
        key = q.enqueue({"text": "fixture"})["id"]
        first = q.claim()
        self.assertIsNone(q.claim())
        with q.transaction() as sql:
            sql("UPDATE proposal_queue SET lease=0 WHERE id=?", (key,))
        next_owner = q.claim()
        self.assertFalse(q.finish(first, ("failed", None, None)))
        self.assertEqual(q.status(key)["state"], "running")
        self.assertTrue(q.finish(next_owner, ("ready", 17, None)))
        self.assertFalse(q.finish(next_owner, ("failed", None, None)))
        self.assertEqual(q.status(key)["job"], 17)

    def test_invalid_settings_and_latency(self):
        with self.assertRaises(RuntimeError):
            run([4], 3)
        with self.assertRaises(RuntimeError):
            run([0], 4)
        self.assertEqual(distribution(range(1, 21))["p95_ms"], 19)
