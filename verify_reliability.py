"""Exercise only disposable local workspaces, a loopback API and synthetic tasks."""

import argparse
import json
import os
import platform
import secrets
import sqlite3
import subprocess
import sys
import tempfile
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from pathlib import Path
from statistics import median
from time import perf_counter
from unittest.mock import patch

import httpx

import jobqueue as q

ROOT = Path(__file__).resolve().parent
SPACES = ("lab.alpha", "lab.beta")
BOOT = """import socket,sys,uvicorn
s=socket.socket()
s.bind(('127.0.0.1',0))
s.listen(128)
print(s.getsockname()[1],flush=True)
uvicorn.Server(uvicorn.Config('api:app',log_level='error',access_log=False)).run(sockets=[s])
"""
CRASH = """import os,jobqueue as q
row=q.claim()
if row and q.process(row)[0]=='ready':
    os._exit(73)
raise RuntimeError('did not reach commit boundary')
"""


def require(value, message):
    if not value:
        raise RuntimeError(message)


def distribution(times):
    ordered = sorted(times)
    return {
        "requests": len(times),
        "p50_ms": round(median(ordered), 2),
        "p95_ms": round(ordered[(95 * len(times) - 1) // 100], 2),
        "max_ms": round(ordered[-1], 2),
    }


@contextmanager
def isolated():
    members = {
        s: {
            n: {role: secrets.token_hex(16)}
            for n, role in [
                ("lead", "admin"),
                ("sam", "submitter"),
                ("other", "submitter"),
                ("amy", "reviewer"),
                ("bob", "reviewer"),
            ]
        }
        for s in SPACES
    }
    with tempfile.TemporaryDirectory(prefix="agent-verify-") as folder:
        base = str(Path(folder) / "tasks")
        with patch.dict(
            os.environ,
            TASK_DB=base,
            QUEUE_DSN="",
            LOCAL_MODEL="",
            AGENT_RAG="tags",
            WORKFLOW_MEMBERS=json.dumps(members),
            TOOL_EXECUTOR="local",
            RAG_PYTHON=sys.executable,
            OPS_COMPARISONS="{}",
            MODEL_ROUTES="{}",
        ):
            yield members


@contextmanager
def server(members, timeout=60):
    start = perf_counter()
    proc = subprocess.Popen(
        [sys.executable, "-c", BOOT], cwd=ROOT, stdout=subprocess.PIPE, text=True
    )
    try:
        port = int(proc.stdout.readline())
        with httpx.Client(
            base_url=f"http://127.0.0.1:{port}", trust_env=False, timeout=timeout
        ) as client:

            def call(
                method, path, space=0, member="sam", body=None, key=None, status=200
            ):
                token = next(iter(members[SPACES[space]][member].values()))
                headers = {"Authorization": "Bearer " + token}
                if key is not None:
                    headers["Idempotency-Key"] = key
                response = client.request(method, path, headers=headers, json=body)
                if isinstance(status, tuple):
                    require(response.status_code in status, "unexpected vote response")
                    return response.status_code
                require(
                    response.status_code == status,
                    f"{method} {path.split('/')[1]}: expected {status}, got {response.status_code}",
                )
                return response.json()

            call("GET", "/solution-delivery", member="lead")
            yield call, round((perf_counter() - start) * 1000, 2)
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=8)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait()
        proc.stdout.close()


def payload(space, i):
    return {
        "scenario": "support",
        "text": f"电脑故障，请报修。模拟组{space}批次{i}",
        "revision": 1,
    }


def install(call):
    for space in range(2):
        config = {
            "scene": "support",
            "action": "save",
            "expected": 0,
            "extra": [],
            "approvals": 2,
            "samples": 10,
            "target": 90,
        }
        require(
            call("PUT", "/solution-delivery", space, "lead", config)["revision"] == 1,
            "version",
        )


def records(space):
    with sqlite3.connect(os.environ["TASK_DB"] + "." + SPACES[space] + ".db") as db:
        return db.execute("""SELECT j.id,j.status,j.body,r.request,c.owner,c.required
            FROM jobs j LEFT JOIN receipts r ON r.job=j.id LEFT JOIN custody c ON c.job=j.id""").fetchall()


def tickets(space):
    with sqlite3.connect(os.environ["TASK_DB"] + "." + SPACES[space] + ".db") as db:
        return db.execute("SELECT count(*) FROM tickets").fetchone()[0]


def load(call, workers, unique):
    work = [
        (space, i) for i in range(unique // 2) for space in (0, 1) for _ in range(2)
    ]

    def submit(pair):
        s, i = pair
        begin = perf_counter()
        job = call(
            "POST", "/queue", s, body=payload(s, i), key=f"request-{i}", status=202
        )
        return job["id"], (perf_counter() - begin) * 1000

    def drain(_):
        while q.once():
            pass

    with ThreadPoolExecutor(workers) as pool:
        begin = perf_counter()
        replies = list(pool.map(submit, work))
        submitted = perf_counter()
        ids = {}
        for pair, (key, _) in zip(work, replies, strict=True):
            require(
                ids.setdefault(pair, key) == key,
                "duplicate request created a second id",
            )
        require(len(set(ids.values())) == unique, "department keys collided")
        start = perf_counter()
        list(pool.map(drain, range(workers)))
        end = perf_counter()
    for s in range(2):
        rows = records(s)
        require(len(rows) == unique // 2 and not tickets(s), "unexpected write count")
        actual = {
            (text, key)
            for _, state, text, key, owner, need in rows
            if (state, owner, need) == ("pending", "sam", 2)
        }
        expected = {
            (payload(s, i)["text"], key) for (dept, i), key in ids.items() if dept == s
        }
        require(
            actual == expected, "wrong owner, department, receipt or approval threshold"
        )
    with q.transaction() as sql:
        states = sql("SELECT state,tries,job,space,id FROM proposal_queue").fetchall()
    require(
        len(states) == unique and all(x[0] == "ready" for x in states),
        "queue not drained",
    )
    mapping = {(SPACES[s], r[3]): r[0] for s in range(2) for r in records(s)}
    require(
        all(mapping.get((space, key)) == job for _, _, job, space, key in states),
        "receipt mismatch",
    )
    return {
        "workers": workers,
        "unique": unique,
        "duplicates": len(work) - unique,
        "ingress": distribution([ms for _, ms in replies]),
        "ingress_rps": round(len(work) / (submitted - begin), 2),
        "planning_seconds": round(end - start, 3),
        "jobs_per_second": round(unique / (end - start), 2),
        "total_seconds": round(end - begin, 3),
        "ready": len(states),
        "retries": sum(t - 1 for _, t, *_ in states),
        "preapproval_writes": tickets(0) + tickets(1),
    }, ids[(0, 0)]


def boundaries(call, key):
    call("GET", "/queue/" + key, 1, status=409)
    call("GET", "/queue/" + key, 0, "other", status=409)
    call("POST", "/queue", 0, body=payload(0, "changed"), key="request-0", status=409)
    call("GET", "/solution-delivery", status=403)
    job = call("GET", "/queue/" + key)["job"]

    def vote(_):
        return call(
            "POST",
            f"/jobs/{job}/decision",
            0,
            "amy",
            {"approved": True},
            status=(200, 409),
        )

    with ThreadPoolExecutor(4) as pool:
        statuses = Counter(pool.map(vote, range(4)))
    require(statuses == {200: 1, 409: 3} and tickets(0) == 0, "repeated vote escaped")
    call("POST", f"/jobs/{job}/decision", 0, "bob", {"approved": True})
    require((tickets(0), tickets(1)) == (1, 0), "unexpected ticket writes")
    return {
        "denied_cross_department": True,
        "denied_peer": True,
        "denied_admin_read": True,
        "conflicting_key_rejected": True,
        "duplicate_votes_rejected": statuses[409],
        "writes_after_first_voter": 0,
        "writes_after_quorum": 1,
        "peer_department_writes": 0,
    }


def recover(call, count):
    key = call(
        "POST", "/queue", body=payload(0, "recovery"), key="recover", status=202
    )["id"]
    result = subprocess.run(
        [sys.executable, "-c", CRASH], cwd=ROOT, timeout=90, check=False
    )
    require(result.returncode == 73, "worker did not stop after commit")
    old = call("GET", "/queue/" + key)
    require(
        old["state"] == "running" and old["tries"] == 1, "missing interrupted lease"
    )
    before = records(0)
    require(
        len(before) == count + 1 and any(x[3] == key for x in before), "missing receipt"
    )
    with q.transaction() as sql:
        sql("UPDATE proposal_queue SET lease=0 WHERE id=?", (key,))
    start = perf_counter()
    require(q.once(), "no recovery")
    ms = round((perf_counter() - start) * 1000, 2)
    require(
        not q.finish((key, SPACES[0], "", 0), ("failed", None, None)), "late completion"
    )
    require(
        not q.finish((key, SPACES[0], "", 1), ("failed", None, None)),
        "double completion",
    )
    after = call("GET", "/queue/" + key)
    require(
        after["state"] == "ready"
        and after["tries"] == 2
        and sorted(records(0)) == sorted(before)
        and tickets(0) == 1,
        "duplicate on recovery",
    )
    return {
        "worker_exit": result.returncode,
        "forced_lease_expiry": True,
        "reclaim_ms": ms,
        "attempts": after["tries"],
        "extra_jobs": 0,
        "extra_tickets": 0,
        "stale_completion_rejected": True,
        "repeat_completion_rejected": True,
    }, key


def run(levels, unique, repeats=1):
    require(
        1 <= repeats <= 10
        and 2 <= unique <= 1000
        and unique % 2 == 0
        and levels
        and all(1 <= n <= 32 for n in levels),
        "invalid load settings",
    )
    output = []
    for index in range(repeats * len(levels)):
        repeat, offset = divmod(index, len(levels))
        n = levels[(offset + repeat) % len(levels)]
        with isolated() as members:
            with server(members) as (call, startup):
                install(call)
                row, key = load(call, n, unique)
                row["round"] = repeat + 1
                row["startup_ms"] = startup
                row["isolation"] = boundaries(call, key)
                row["recovery"], recovered = recover(call, unique // 2)
            with server(members) as (again, restart):
                require(
                    again("GET", "/queue/" + recovered)["state"] == "ready",
                    "lost queue state",
                )
                require(
                    again("GET", "/solution-delivery", member="lead")["support"][
                        "history"
                    ][0]["done"]
                    == 1,
                    "lost version state",
                )
                row["restart_ms"] = restart
            output.append(row)
            print(f"{n} workers verified", file=sys.stderr, flush=True)
    return {
        "platform": platform.system(),
        "arch": platform.machine(),
        "python": platform.python_version(),
        "sqlite": sqlite3.sqlite_version,
        "api": "uvicorn loopback",
        "backend": "SQLite",
        "model": "off",
        "runs": output,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--levels", nargs="+", type=int, default=[1, 4, 8])
    parser.add_argument("--unique", type=int, default=24)
    parser.add_argument("--repeats", type=int, default=1)
    args = parser.parse_args()
    print(json.dumps(run(args.levels, args.unique, args.repeats), indent=2))
