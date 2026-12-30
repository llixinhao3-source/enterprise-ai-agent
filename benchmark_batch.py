"""Two fresh worker processes with a forced stop at a persisted checkpoint."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import batches
import jobqueue as q
import service


def consume(key, count):
    q.init()
    with q.transaction() as sql:
        start = batches.status(sql, key)["completed"]
    print(f"Starting item {start + 1}", flush=True)
    for _ in range(count):
        if not q.batch_once():
            raise RuntimeError("No runnable batch")
    if count == 63:
        os._exit(63)  # simulated process loss after committing item 63


def run():
    with tempfile.TemporaryDirectory() as tmp:
        os.environ.update(
            TASK_DB=str(Path(tmp) / "tasks.db"),
            QUEUE_DSN="",
            LOCAL_MODEL="",
            AGENT_RAG="tags",
            RAG_PYTHON="",
        )
        q.init()
        entries = [
            {"scenario": "training", "text": f"培训完成，请归档第 {n} 份资料"}
            for n in range(1, 101)
        ]
        with q.transaction() as sql:
            key = batches.create(sql, entries, "example")["id"]
        for count, expected in [(63, 63), (37, 0)]:
            result = subprocess.run(
                [sys.executable, __file__, key, str(count)], check=False
            )
            assert result.returncode == expected
            with q.transaction() as sql:
                state = batches.status(sql, key)
            if count == 63:
                assert state["completed"] == 63
                first = state["jobs"]
                resumed_at = state["completed"] + 1
        assert state["state"] == "completed" and first == state["jobs"][:63]
        with service.database() as db:
            rows = db.execute("SELECT id,body,status FROM jobs ORDER BY id").fetchall()
            assert len(rows) == 100 and [r[0] for r in rows] == state["jobs"]
            assert all(
                body == entries[i]["text"] and status == "pending"
                for i, (_, body, status) in enumerate(rows)
            )
            assert db.execute("SELECT count(*) FROM receipts").fetchone()[0] == 100
            assert db.execute("SELECT count(*) FROM notes").fetchone()[0] == 0
        print(
            json.dumps(
                {
                    "checkpoint": len(first),
                    "resumed_at": resumed_at,
                    "pending": len(rows),
                    "notes": 0,
                }
            )
        )


if __name__ == "__main__":
    if len(sys.argv) == 1:
        run()
    else:
        consume(sys.argv[1], int(sys.argv[2]))
