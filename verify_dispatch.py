"""Crash after all local writes but before COMMIT, then recover with the real CLI."""

import json
import os
import sqlite3
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from verify_execution import ROOT, server

CRASH = """
import os, service, workflows, delivery_queue as queue
original = workflows.execute
def crash(*args):
    original(*args)
    assert args[0].execute('SELECT count(*) FROM tool_receipt').fetchone()[0]==3
    os._exit(73)
workflows.execute = crash
with service.database() as db:
    ticket=queue.claim(db,'runner-a')
    queue.beat(db,ticket)
    queue.execute(db,ticket)
"""


def rows(db):
    with sqlite3.connect(db) as conn:
        return {
            table: conn.execute("SELECT count(*) FROM " + table).fetchone()[0]
            for table in ("shipments", "tickets", "notes", "attempts", "tool_receipt")
        }


def verify(tmp):
    db = str(Path(tmp) / "jobs.db")
    env = {
        k: v
        for k, v in os.environ.items()
        if k in {"PATH", "HOME", "LANG", "SYSTEMROOT", "TMPDIR"}
    }
    env.update(TASK_DB=db, LOCAL_MODEL="", AGENT_RAG="tags")

    def run(*args):
        return subprocess.run(
            [sys.executable, *args],
            cwd=ROOT,
            env=env,
            timeout=30,
            check=False,
            stdout=subprocess.PIPE,
        ).returncode

    with server(env) as c:
        c.post(
            "/jobs",
            json={
                "scenario": "logistics",
                "text": "测试运单外箱破损",
                "extra": ["ticket", "note"],
            },
        ).raise_for_status()
        path = "/jobs/1"
        p = (
            c.post(
                path + "/handoff",
                json={"protocol": "execution/1", "target": "server", "expected": 0},
            )
            .raise_for_status()
            .json()
        )
        payload = {
            "execution_revision": 1,
            "checkpoint": p["checkpoint"],
            "preferred": "runner-a",
            "priority": 2,
        }
        assert (
            c.post(path + "/dispatch", json=payload).raise_for_status().json()["status"]
            == "queued"
        )
        assert run("-c", CRASH) == 73
        rolled_back = rows(db)
        assert not any(rolled_back.values())

        def worker():
            return run("execution_worker.py", "runner-b", "--once")

        assert worker() == 0
        after = c.get(path).json()
        assert after["delivery"]["worker"] == "runner-a" and after["status"] == "queued"
        time.sleep(max(0, after["delivery"]["expires"] - time.time() + 0.15))
        assert worker() == 0
        job = c.get(path).json()
        assert (
            job["status"] == "done"
            and job["delivery"]["worker"] == "runner-b"
            and job["delivery"]["generation"] == 2
        )
        assert c.post(path + "/dispatch", json=payload).status_code == 409
        assert worker() == 0
        final = rows(db)
        assert list(final.values()) == [1, 1, 1, 1, 3]
        metrics = c.get("/dispatch").raise_for_status().json()
        assert metrics["worker_completed"] == 1
        return {
            "scope": "local SQLite / separate processes",
            "exit_code": 73,
            "after_crash": rolled_back,
            "after_takeover": final,
            "generation": job["delivery"]["generation"],
            "attempt_units": metrics["attempt_units"],
            "elapsed_seconds": metrics["mean_completed_seconds"],
        }


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    with tempfile.TemporaryDirectory() as tmp:
        print(json.dumps(verify(tmp), indent=2))
