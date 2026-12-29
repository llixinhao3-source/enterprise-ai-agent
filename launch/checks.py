import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from fastapi.testclient import TestClient

from business.listing_rules import options
from launch import api, pipeline, store


class Flow(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        env = patch.dict(
            os.environ,
            LISTING_DB=tmp.name + "/test.db",
            LAUNCH_EMBED="",
            LAUNCH_MODEL="",
        )
        env.start()
        self.addCleanup(env.stop)
        self.client = TestClient(api.app)
        roles = patch.dict(api.keys, operator="writer", reviewer="checker")
        roles.start()
        self.addCleanup(roles.stop)

    def test_access(self):
        body = dict(sku="OR-101", request_id="a")
        self.assertEqual(self.client.post("/jobs", json=body).status_code, 403)
        writer = {"Authorization": "Bearer writer"}
        row = self.client.post("/jobs", headers=writer, json=body).json()
        self.assertEqual(row["status"], "pending")
        path = f"/jobs/{row['id']}/review"
        self.assertEqual(
            self.client.post(path, headers=writer, json={"approve": True}).status_code,
            403,
        )
        result = self.client.post(
            path, headers={"Authorization": "Bearer checker"}, json={"approve": True}
        )
        self.assertEqual(result.json()["status"], "listed")
        self.assertEqual(len(self.client.get("/jobs/1").json()["events"]), 2)

    def test_holds(self):
        for sku in ["OR-102", "OR-103", "OR-105"]:
            row = store.prepare(sku, sku)
            self.assertEqual(row["status"], "blocked")
            self.assertNotIn("after", row)
            with self.assertRaises(ValueError):
                store.review(row["id"], True)

    def test_stale(self):
        row = store.prepare("OR-101", "once")
        with patch.object(store, "config", return_value={}):
            with self.assertRaises(ValueError):
                store.review(row["id"], True)
        self.assertEqual(store.review(row["id"], False)["status"], "rejected")

    def test_race(self):
        job = store.prepare("OR-101", "a")["id"]
        self.assertEqual(store.prepare("OR-101", "a")["id"], job)
        with self.assertRaises(ValueError):
            store.prepare("OR-104", "a")
        second = store.prepare("OR-101", "b")["id"]

        def vote(identifier):
            try:
                return store.review(identifier, True)["status"]
            except ValueError:
                return "conflict"

        with ThreadPoolExecutor(4) as pool:
            self.assertEqual(list(pool.map(vote, [job, second] * 4)).count("listed"), 1)
        with store.database() as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM shelf").fetchone()[0], 1)

    def test_conflict_outside_retrieval_window(self):
        cfg = pipeline.config()
        cfg["evidence"] = [cfg["evidence"][1]] * 24 + [cfg["evidence"][2]]
        self.assertIn("冲突", pipeline.run(cfg, "OR-102")["reason"])

    def test_unsafe_copy(self):
        cfg = pipeline.config()
        cfg["templates"] = ["永久保值", "纯金"]
        self.assertEqual(options(cfg, cfg["catalog"][0], cfg["evidence"][0]), [])

    def test_unknown_sku(self):
        with self.assertRaises(ValueError):
            store.prepare("unknown", "abc")
