import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock, patch

from redis.exceptions import ConnectionError

import connector_gateway as gateway
import connector_queue as q
import connector_worker as worker
import service
import test_connectors
import workspace

SPACE = "lab.alpha"


class Queue(unittest.TestCase):
    def setUp(self):
        c = self.c = test_connectors.Connectors()
        self.addCleanup(c.doCleanups)
        c.setUp()
        self.form = c.publish("wecom")
        self.enable = {"action": "enable", "name": "wecom", "version": 0}
        c.call("lead", "schedule", self.enable)
        self.broker = Mock()
        self.broker.zpopmin.return_value = []
        self.clock = self.enterContext(patch("connector_queue.now", return_value=100))
        self.addCleanup(workspace.scope.reset, workspace.scope.set(SPACE))

    def run_one(self):
        return worker.tick(SPACE, self.broker)

    def test_authority(self):
        self.c.call("sam", "schedule", self.enable, 403)
        self.c.call("lead", "schedule", self.enable, 409)
        self.assertIsNone(self.c.call("sam")["scheduler"])
        self.assertFalse(self.c.call(space=1)["scheduler"]["auto"])
        j = self.c.call("sam", "submit", self.form)["job"]
        self.assertIsNone(self.run_one())
        self.c.call("amy", "vote", {"job": j, "approved": True})
        self.c.deliver(j, status=409)
        self.c.register("wecom", 1, False)
        r = self.run_one()
        self.assertEqual((r["attempts"], r["schedule"]["phase"]), (0, "paused"))
        self.c.register("wecom", 2)
        self.c.call(
            "lead",
            "schedule",
            {"action": "requeue", "job": j, "version": r["schedule"]["version"]},
        )
        self.assertEqual(self.run_one()["state"], "done")

    def test_manual_and_priority(self):
        a = self.c.approve(self.form)
        self.c.call("lead", "schedule", dict(self.enable, action="disable", version=1))
        b = self.c.approve(self.form)
        self.c.call("lead", "schedule", {"action": "urgent", "job": b, "version": 0})
        self.broker.zadd.side_effect = ConnectionError()
        self.assertEqual(self.run_one()["schedule"]["priority"], 1)
        self.assertEqual(self.c.call()["scheduler"]["transport"], "sqlite")
        self.assertEqual(self.run_one()["schedule"]["priority"], 0)
        self.assertEqual(self.c.deliver(a)["attempts"], 1)

    def test_backoff(self):
        j = self.c.approve(self.form)
        with patch.object(gateway, "invoke", side_effect=TimeoutError):
            for stamp, due in [(100, 102), (102, 106), (106, 106)]:
                self.clock.return_value = stamp
                r = self.run_one()
                self.assertEqual(r["schedule"]["due"], due)
                self.assertIsNone(self.run_one())
        self.assertEqual(r["schedule"]["phase"], "dead")
        cmd = {"action": "requeue", "job": j, "version": r["schedule"]["version"]}
        self.c.call("lead", "schedule", cmd)
        self.c.call("lead", "schedule", cmd, 409)
        self.assertEqual(self.run_one()["attempts"], 4)

    def test_expiry(self):
        j = self.c.approve(self.form)
        with service.database() as db:
            _, n, v = q.claim(db, self.broker, "key")
            self.clock.return_value += q.LEASE
            q.claim(db, self.broker, "key")
            with self.assertRaises(ValueError):
                gateway.attempt(db, j, n, False, v)
            self.clock.return_value += q.LEASE
            q.claim(db, self.broker, "key")
            self.clock.return_value += q.LEASE
            self.assertIsNone(q.claim(db, self.broker, "key"))
            self.assertEqual(q.info(db, j)["phase"], "dead")

    def test_workers(self):
        self.c.approve(self.form)
        with ThreadPoolExecutor(2) as pool:
            rows = list(pool.map(lambda _: self.run_one(), range(2)))
        self.assertEqual([r["attempts"] for r in rows if r], [1])

    def test_conflict_does_not_retry(self):
        form = self.c.publish("calendar")
        self.c.call("lead", "schedule", {**self.enable, "name": "calendar"})
        self.c.approve(form)
        job = self.c.approve(form)
        self.assertEqual(self.run_one()["state"], "done")
        result = self.run_one()
        self.assertEqual(result["schedule"]["phase"], "blocked")
        self.assertIsNone(self.run_one())
        self.c.call(
            "lead",
            "schedule",
            {"action": "requeue", "job": job, "version": result["schedule"]["version"]},
            409,
        )

    def test_stale_redis_candidate(self):
        first = self.c.approve(self.form)
        second = self.c.approve(self.form)
        self.c.call(
            "lead", "schedule", {"action": "urgent", "job": second, "version": 1}
        )
        self.broker.zpopmin.return_value = [(str(first).encode(), 0)]
        self.assertEqual(self.run_one()["schedule"]["priority"], 1)
        self.broker.zpopmin.return_value = [(str(second).encode(), 0)]
        self.assertEqual(self.run_one()["schedule"]["priority"], 0)
        self.assertIsNone(self.run_one())
