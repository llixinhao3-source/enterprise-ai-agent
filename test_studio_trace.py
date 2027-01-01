import json
import unittest
from unittest.mock import patch

import demo_diagnostics
import studio_trace as trace
import test_connectors


class Diagnostics(unittest.TestCase):
    def setUp(self):
        self.c = test_connectors.Connectors()
        self.addCleanup(self.c.doCleanups)
        self.c.setUp()
        self.form = self.c.publish("calendar")

    def test_scope_and_clear(self):
        j = self.c.approve(self.form)
        self.c.deliver(j, outage=True)
        record = self.c.call()["diagnostics"][0]
        self.assertEqual(record["alert"], "manual")
        self.assertNotIn(
            self.form["values"]["会议室"], json.dumps(record, ensure_ascii=False)
        )
        for role in ["amy", "sam", "other"]:
            self.assertEqual(self.c.call(role)["diagnostics"], [])
        self.assertEqual(self.c.call(space=1)["diagnostics"], [])
        self.c.deliver(j, 1)
        final = self.c.call()["diagnostics"][0]
        self.assertIsNone(final["alert"])
        self.assertEqual(record["id"], final["id"])
        self.assertEqual(
            [e["label"].split(" · ")[-1] for e in final["timeline"][-2:]],
            ["超时", "成功"],
        )
        self.assertTrue(all(e["ms"] >= 0 for e in final["timeline"][-2:]))

    def test_overdue(self):
        self.c.call("sam", "submit", self.form)
        with patch.dict(trace.RULES, approval_warning_seconds=0):
            self.assertEqual(self.c.call()["diagnostics"][0]["alert"], "overdue")

    def test_model_and_conflict(self):
        model, conflict, recovered = demo_diagnostics.demo()
        self.assertEqual(len(model["calls"]), 1)
        self.assertEqual(
            model["usage"],
            {"enabled": True, "input": 800, "output": 40, "cny": "0.0020"},
        )
        self.assertIsNotNone(model["timeline"][0]["ms"])
        self.assertEqual(conflict["alert"], "blocked")
        self.assertEqual(recovered["state"], "已完成")
        self.assertFalse(recovered["usage"]["enabled"])

    def test_incomplete_meter(self):
        rows = [
            {"input": 1, "output": 0, "estimated_cny": "0.01"},
            {"input": 3, "output": None},
        ]
        self.assertEqual(
            trace.meter(rows, True),
            {"enabled": True, "input": 4, "output": None, "cny": None},
        )
        self.assertIsNone(trace.meter([], True)["cny"])

    def test_dispatch_alerts(self):
        for phase, online, expected in [
            ("waiting", False, "offline"),
            ("waiting", True, "retry"),
            ("dead", False, "dead"),
            ("paused", True, "paused"),
            ("running", True, "expired"),
        ]:
            delivery = {"state": "retry", "schedule": {"phase": phase, "due": 10}}
            self.assertEqual(trace.classify("done", delivery, 2, 20, online), expected)

    def test_legacy_and_denied(self):
        import sqlite3
        from contextlib import closing

        import governance
        import workspace

        with closing(sqlite3.connect(":memory:")) as db:
            db.executescript(governance.SCHEMA)
            governance.log(db, "submitted", 1)
            governance.log(db, "tool_denied", 1, reason="not for display")
            ctx = {"studio": {"title": "申请"}}
            first = trace.project(db, 1, "pending", ctx, None, False)
            self.assertEqual(first["alert"], "denied")
            self.assertNotIn("not for display", str(first))
            governance.log(db, "approved", 1, count=1, required=1)
            updated = trace.project(db, 1, "done", ctx, None, False)
            self.assertIsNone(updated["alert"])
            self.assertEqual(first["id"], updated["id"])
            token = workspace.scope.set("another.space")
            try:
                other = trace.project(db, 1, "done", ctx, None, False)
                self.assertNotEqual(first["id"], other["id"])
            finally:
                workspace.scope.reset(token)
