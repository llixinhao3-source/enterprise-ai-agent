"""Use the real business plugins locally. Docker lifecycle is simulated here."""

import json
import os
import subprocess
import unittest
from unittest.mock import patch

import governance
import runtime
import sandbox
import sandbox_worker
import tool_gateway
import workflows


def reply(args, **kw):
    packet = json.loads(kw["input"])
    result = sandbox_worker.evaluate(packet)
    return subprocess.CompletedProcess(args, 0, json.dumps(
        dict(result=result, cpu_us=700, rss_kib=11000)
    ).encode())


class Isolation(unittest.TestCase):
    def setUp(self):
        self.db = runtime.connect(":memory:")
        self.addCleanup(self.db.close)
        self.enterContext(patch.dict(os.environ, TOOL_EXECUTOR="docker"))
        self.enterContext(patch("sandbox.shutil.which", return_value="docker"))
        self.run_cli = self.enterContext(patch("sandbox.subprocess.run", side_effect=reply))
        self.text = "模拟记录 88"

    def task(self, scene="logistics", primary="shipment", extra=("ticket",)):
        steps = workflows.prepare(scene, primary, list(extra))
        return runtime.record(self.db, self.text, primary, "pass", (scene, steps))

    def audit(self, job):
        event = governance.events(self.db, job)[0]["detail"]
        self.assertNotIn(self.text, json.dumps(event, ensure_ascii=False))
        return event["sandbox"]

    def test_same_intent_and_minimum_data(self):
        a = self.task()
        self.assertEqual(runtime.decide(self.db, a, True), {"shipment": 1, "ticket": 1})
        b = self.task("operations", "note", ("report",))
        self.assertEqual(runtime.decide(self.db, b, True)["report"], {"tickets": 1, "notes": 1})
        self.assertEqual(json.loads(self.run_cli.call_args.kwargs["input"]),
                         {"tool": "report", "counts": {"tickets": 1, "notes": 1}})
        self.assertEqual([r["state"] for r in self.audit(b)], ["ok", "ok"])
        self.assertEqual(self.audit(b)[0]["cpu_us"], 700)
        ids = set()
        for call in self.run_cli.call_args_list:
            args = call.args[0]
            self.assertNotIn(self.text, str(args))
            self.assertNotIn("-v", args)
            self.assertTrue({"--read-only", "--network=none", "--cap-drop=ALL",
                             "--memory=128m", "--cpus=0.5", "--pids-limit=16"} <= set(args))
            ids.add(args[args.index("--name")+1])
        self.assertEqual(len(ids), 4)

    def test_timeout_rolls_back_whole_plan(self):
        def slow(args, **kw):
            if args[1] == "rm":
                return subprocess.CompletedProcess(args, 0)
            if json.loads(kw["input"])["tool"] == "ticket":
                raise subprocess.TimeoutExpired(args, 5)
            return reply(args, **kw)
        self.run_cli.side_effect = slow
        job = self.task()
        runtime.decide(self.db, job, True)
        result = self.audit(job)
        self.assertEqual(result[1]["state"], "timeout")
        self.assertEqual(result[1]["cleanup"], "removed")
        self.assertEqual(self.run_cli.call_args.args[0][-1], "agent-"+result[1]["run"])
        for table in ("tickets", "shipments", "tool_usage", "tool_receipt"):
            self.assertEqual(self.db.execute(f"SELECT count(*) FROM {table}").fetchone()[0], 0)
        self.run_cli.side_effect = reply
        workflows.retry(self.db, job)
        self.assertEqual(tool_gateway.policy(self.db, "ticket")["used"], 1)

    def test_missing_runtime_never_falls_back(self):
        with patch("sandbox.shutil.which", return_value=None):
            job = self.task()
            runtime.decide(self.db, job, True)
        self.run_cli.assert_not_called()
        self.assertEqual(self.audit(job)[0]["state"], "unavailable")
        self.assertEqual(tool_gateway.policy(self.db, "shipment")["used"], 0)

    def test_bad_response(self):
        self.run_cli.side_effect = None
        for data in (b"{}", b"x"*65537, json.dumps(dict(
                result={"table":"notes","body":self.text}, cpu_us=1, rss_kib=5)).encode()):
            self.run_cli.return_value = subprocess.CompletedProcess([], 0, data)
            job = self.task()
            runtime.decide(self.db, job, True)
            self.assertEqual(self.audit(job)[0]["state"], "invalid")
        self.assertEqual(self.db.execute("SELECT count(*) FROM notes").fetchone()[0], 0)

    def test_no_downgrade(self):
        job = self.task()
        with patch.dict(os.environ, TOOL_EXECUTOR="local"):
            with self.assertRaises(tool_gateway.Denied):
                runtime.decide(self.db, job, True)
        self.assertEqual(governance.snapshot(self.db, job)["approved"], 0)
        self.run_cli.assert_not_called()

    def test_cleanup_not_confirmed(self):
        self.run_cli.side_effect = subprocess.TimeoutExpired("docker", 5)
        job = self.task()
        runtime.decide(self.db, job, True)
        self.assertEqual(self.audit(job)[0]["cleanup"], "unconfirmed")
