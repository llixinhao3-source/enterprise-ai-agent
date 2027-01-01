"""Reproduce offline observations against a disposable, socket-only Redis."""

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from unittest.mock import patch

import redis

import connector_gateway as gateway
import connector_queue as q
import connector_worker as worker
import service
import test_connectors
import workspace

SPACE = "lab.alpha"


def verify(url):
    broker = redis.Redis.from_url(url)
    for _ in range(100):
        try:
            if broker.ping():
                break
        except redis.ConnectionError:
            time.sleep(0.05)
    else:
        raise RuntimeError("Redis unavailable")
    c = test_connectors.Connectors()
    token = workspace.scope.set(SPACE)
    try:
        c.setUp()
        return run(broker, url, c)
    finally:
        c.doCleanups()
        workspace.scope.reset(token)


def run(broker, url, c):
    form = c.publish("wecom")
    c.call("lead", "schedule", {"action": "enable", "version": 0, "name": "wecom"})
    a, b = [c.approve(form) for _ in range(2)]
    c.call("lead", "schedule", {"action": "urgent", "job": b, "version": 1})

    def once():
        subprocess.run(
            [sys.executable, "connector_worker.py", "--once", "--space", SPACE],
            env={**os.environ, "REDIS_URL": url},
            check=True,
            timeout=30,
        )

    once()
    with service.database() as db:
        assert (
            gateway.history(db, b)["state"] == "done"
            and not gateway.history(db, a)["attempts"]
        )
        key = "connector:v1:" + SPACE
        assert broker.zcard(key) == 1
        broker.delete(key)
        with patch.object(q, "now", return_value=q.now() - q.LEASE - 1):
            db.execute("UPDATE connector_tasks SET due=0 WHERE job=?", (a,))
            db.commit()
            assert q.claim(db, broker, key)[0] == a
        once()
        r = gateway.history(db, a)
        assert (
            r["attempts"] == 1 and r["schedule"]["losses"] == 1 and r["state"] == "done"
        )
        assert q.snapshot(db)["transport"] == "redis"
    j = c.approve(form)
    trace = []
    stamp = q.now()
    with patch.object(gateway, "invoke", side_effect=TimeoutError):
        for at in (stamp, stamp + 2, stamp + 6):
            with patch.object(q, "now", return_value=at):
                row = worker.tick(SPACE, broker)
                trace.append(row["schedule"]["due"] - at)
    assert trace == [2, 4, 0] and row["schedule"]["phase"] == "dead"
    c.call(
        "lead",
        "schedule",
        {"action": "requeue", "job": j, "version": row["schedule"]["version"]},
    )
    once()
    row = c.deliver(j)
    assert row["attempts"] == 4 and row["state"] == "done"
    return {
        "priority": [b, a],
        "recovered": a,
        "attempts": r["attempts"],
        "delays": trace[:2],
        "events": [e["state"] for e in row["events"]],
    }


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(dir="/tmp") as root:
        sock = root + "/test.sock"
        with subprocess.Popen(
            [
                "redis-server",
                "--port",
                "0",
                "--unixsocket",
                sock,
                "--save",
                "",
                "--appendonly",
                "no",
                "--dir",
                root,
            ],
            stdout=subprocess.DEVNULL,
        ) as proc:
            try:
                result = verify("unix://" + sock)
            finally:
                proc.terminate()
    Path("experiments/scheduler/results.json").write_text(
        json.dumps(result, indent=2) + "\n"
    )
