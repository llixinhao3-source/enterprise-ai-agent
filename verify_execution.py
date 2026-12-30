"""Independent API and Node processes, synthetic data, two clean restarts."""

import json
import os
import secrets
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent


@contextmanager
def server(env):
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "api:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--log-level",
            "warning",
        ],
        env=env,
        cwd=ROOT,
    )
    try:
        with httpx.Client(
            base_url=f"http://127.0.0.1:{port}", trust_env=False, timeout=20
        ) as client:
            for _ in range(150):
                if proc.poll() is not None:
                    raise RuntimeError("API exited")
                try:
                    client.get("/").raise_for_status()
                    break
                except httpx.ConnectError:
                    time.sleep(0.1)
            else:
                raise TimeoutError("API start")
            yield client
    finally:
        proc.terminate()
        proc.wait(timeout=20)


def verify(tmp):
    key = secrets.token_hex(24)
    db = str(Path(tmp) / "tasks.db")
    base = {
        k: v
        for k, v in os.environ.items()
        if k in {"PATH", "HOME", "LANG", "SYSTEMROOT", "TMPDIR"}
    }
    env = dict(
        base,
        TASK_DB=db,
        LOCAL_MODEL="",
        AGENT_RAG="tags",
        EXECUTION_DEVICES=json.dumps({"desk-a": key}),
    )
    with server(env) as c:
        job = (
            c.post(
                "/jobs",
                json={
                    "scenario": "logistics",
                    "text": "运单 L203 外箱破损",
                    "extra": ["ticket", "note"],
                },
            )
            .raise_for_status()
            .json()
        )
        path = "/jobs/" + str(job["id"])
        frozen = (
            c.post(
                path + "/handoff",
                json={
                    "protocol": "execution/1",
                    "target": "desktop",
                    "device": "desk-a",
                    "expected": 0,
                },
            )
            .raise_for_status()
            .json()
        )
        assert frozen["phase"] == "prepare"
    with server(env) as c:
        assert c.get(path).json()["execution"] == frozen
        node = subprocess.run(
            ["node", "desktop_worker.mjs", str(job["id"]), "1", "desk-a"],
            env=dict(base, DEVICE_KEY=key, WORKFLOW_URL=str(c.base_url)),
            cwd=ROOT,
            stdout=subprocess.PIPE,
            timeout=35,
            check=True,
        )
        pending = c.get(path).json()
        p = pending["execution"]
        assert p["phase"] == "approval" and not pending["attempts"]
        assert json.loads(node.stdout)["manifest"] == p["manifest"]
        assert p["manifest"]["actions"] == ["shipment", "ticket", "note"]
    with server(env) as c:
        assert c.get(path).json()["execution"] == p
        body = {
            "approved": True,
            "execution_revision": 1,
            "checkpoint": p["checkpoint"],
        }
        done = c.post(path + "/decision", json=body).raise_for_status().json()
        assert done["execution"]["phase"] == "done"
        replay = c.post(path + "/decision", json=body).status_code
        assert replay == 409
        attempts = len(c.get(path).json()["attempts"])
        assert attempts == 1
    with sqlite3.connect(db) as conn:
        counts = {
            table: conn.execute("SELECT count(*) FROM " + table).fetchone()[0]
            for table in ("shipments", "tickets", "notes")
        }
        assert list(counts.values()) == [1, 1, 1]
    return {
        "scope": "local processes, synthetic input",
        "api_restarts": 2,
        "manifest": p["manifest"],
        "attempts": attempts,
        "rows": counts,
        "replayed_decision_http": replay,
    }


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Do not disable assertions")
    with tempfile.TemporaryDirectory() as tmp:
        print(json.dumps(verify(tmp), indent=2))
