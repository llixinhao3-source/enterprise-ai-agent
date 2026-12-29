"""Local synthetic benchmark. No external database or business writes."""

from concurrent.futures import ThreadPoolExecutor
import json, os, time, tempfile, sys
from pathlib import Path
from unittest.mock import patch
import jobqueue as q
import service


def run(dsn="", count=24, workers=4):
    with (
        tempfile.TemporaryDirectory() as tmp,
        patch.dict(
            os.environ,
            TASK_DB=str(Path(tmp) / "jobs.db"),
            QUEUE_DSN=dsn,
            LOCAL_MODEL="",
            AGENT_RAG="tags",
        ),
    ):
        q.init()
        start = time.monotonic()
        keys = [
            q.enqueue(dict(scenario="support", text=f"电脑故障 {i}"))["id"]
            for i in range(count)
        ]

        def drain(_):
            while q.once():
                pass

        with ThreadPoolExecutor(workers) as pool:
            list(pool.map(drain, range(workers)))
        elapsed = time.monotonic() - start
        tasks = [q.status(k) for k in keys]
        with service.database() as db:
            pending = db.execute(
                "SELECT count(*) FROM jobs WHERE status='pending'"
            ).fetchone()[0]
            writes = db.execute("SELECT count(*) FROM tickets").fetchone()[0]
        unique = len({t["job"] for t in tasks if t["state"] == "ready"})
        assert pending == unique == count and writes == 0
        return dict(
            queue="postgres" if dsn else "sqlite",
            workers=workers,
            submitted=count,
            unique_pending=unique,
            ticket_writes=writes,
            seconds=round(elapsed, 3),
            jobs_per_second=round(count / elapsed, 2),
        )


if __name__ == "__main__":
    if "--postgres" in sys.argv:
        import pgserver

        with tempfile.TemporaryDirectory() as tmp:
            server = pgserver.get_server(Path(tmp) / "data")
            try:
                print(json.dumps(run(server.get_uri()), indent=2))
            finally:
                server.cleanup()
    else:
        print(json.dumps(run(), indent=2))
