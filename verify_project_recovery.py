"""Real crash after rendering, before commit. Dedicated disposable services only."""

import tempfile, json, os, sys, time, subprocess, threading, socket, math
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from statistics import median
from contextlib import contextmanager
import httpx, psycopg, redis, uvicorn
from fastapi import FastAPI
from verify_reliability import isolated, SPACES
import preview_project as project
from project_health import LEASE_SECONDS


def crash():
    original = project.dispatch

    def stop_after_render(key, tool, **kw):
        value = original(key, tool, **kw)
        if tool == "render":
            os._exit(75)
        return value

    project.dispatch = stop_after_render
    project.once()


@contextmanager
def serve():
    app = FastAPI()
    app.include_router(project.router)
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    server = uvicorn.Server(uvicorn.Config(app, log_level="error", access_log=False))
    thread = threading.Thread(
        target=server.run, kwargs=dict(sockets=[sock]), daemon=True
    )
    thread.start()
    try:
        for _ in range(500):
            if server.started:
                break
            time.sleep(0.02)
        with httpx.Client(
            base_url=f"http://127.0.0.1:{sock.getsockname()[1]}/projects/",
            timeout=90,
            trust_env=False,
        ) as c:
            yield c
    finally:
        server.should_exit = True
        thread.join(5)


def main():
    if os.getenv("PREVIEW_TEST_DATABASE") != "disposable":
        raise RuntimeError("only disposable services")
    with psycopg.connect(os.environ["PREVIEW_PG"]) as db:
        if db.execute(
            "SELECT 1 FROM pg_namespace WHERE nspname LIKE 'preview_%'"
        ).fetchone():
            raise RuntimeError("requires a fresh database")
    wake = redis.Redis.from_url(os.environ["PREVIEW_REDIS"])
    if wake.dbsize():
        raise RuntimeError("requires empty Redis")
    with isolated() as members, serve() as client:

        def call(route, data=None, user="sam"):
            token = next(iter(members[SPACES[0]][user].values()))
            result = client.request(
                "POST" if data is not None else "GET",
                route,
                headers={"Authorization": "Bearer " + token},
                json=data,
            )
            return result.raise_for_status().json()

        def plan(i):
            return call(
                "plan", dict(text="制作咖啡新品短片", token=f"recovery-{i:03d}")
            )["id"]

        first = plan(0)
        call(first + "/queue", {})
        with tempfile.TemporaryDirectory() as folder:
            fault = subprocess.run(
                [sys.executable, __file__, "--fault"],
                timeout=90,
                env={**os.environ, "TMPDIR": folder},
            )
        assert fault.returncode == 75
        begin = time.monotonic()
        assert call(first)["status"] == "running"

        def enqueue(key):
            t = time.monotonic()
            result = call(key + "/queue", {})
            assert result["status"] == "queued"
            return 1000 * (time.monotonic() - t)

        with ThreadPoolExecutor(4) as pool:
            keys = list(pool.map(plan, range(1, 13)))
        with ThreadPoolExecutor(24) as pool:
            elapsed = sorted(pool.map(enqueue, keys * 4))
        health = lambda: call("catalog/health", user="lead")
        queued = health()
        assert queued["waiting"] == 12 and queued["running"] == 1, queued
        wake.delete("preview:v7:ready")
        assert wake.llen("preview:v7:ready") == 0
        start = time.monotonic()
        workers = []
        try:
            for _ in range(2):
                workers.append(subprocess.Popen([sys.executable, "preview_project.py"]))
            pending = set(keys)
            while pending and time.monotonic() - begin < LEASE_SECONDS - 3:
                for k in list(pending):
                    if call(k)["status"] == "done":
                        pending.remove(k)
                if pending:
                    time.sleep(0.4)
            assert not pending, pending
            batch = time.monotonic() - start
            assert sum(e["event"] == "running" for e in call(first)["history"]) == 1
            while time.monotonic() - begin < LEASE_SECONDS + 40:
                row = call(first)
                if row["status"] == "done":
                    break
                time.sleep(0.5)
            recovery = time.monotonic() - begin
            assert row["status"] == "done" and row["receipt"]["attempt"] == 2
            for k in [first] + keys:
                task = call(k)
                assert sum(e["event"] == "delivered" for e in task["history"]) == 1
                assert task["receipt"]["attempt"] == (2 if k == first else 1)
            final = health()
            assert not any(final[k] for k in ("waiting", "running", "failed"))
            print(
                json.dumps(
                    dict(
                        concurrency=24,
                        requests=len(elapsed),
                        distinct=len(keys),
                        enqueue_p50_ms=round(median(elapsed), 1),
                        enqueue_p95_ms=round(
                            elapsed[math.ceil(0.95 * len(elapsed)) - 1], 1
                        ),
                        workers=2,
                        notifications_at_restart=0,
                        batch_seconds=round(batch, 2),
                        lease_seconds=LEASE_SECONDS,
                        recovery_seconds=round(recovery, 2),
                        recovered_attempt=row["receipt"]["attempt"],
                        deliveries=len(keys) + 1,
                        duplicate_deliveries=0,
                        final=final,
                    ),
                    indent=2,
                )
            )
        finally:
            for w in workers:
                w.terminate()
            for w in workers:
                w.wait(timeout=10)


if __name__ == "__main__":
    if os.getenv("PREVIEW_TEST_DATABASE") != "disposable":
        raise SystemExit("use disposable services")
    if sys.argv[1:] == ["--fault"]:
        crash()
    else:
        main()
