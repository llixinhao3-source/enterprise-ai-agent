"""Local service experiment with an isolated demo employee, never a live tenant."""

import json, threading, concurrent.futures
from test_project_center import Center


def run():
    c = Center()
    try:
        c.setUp()
        c.login(project="cafe-summer")
        key = c.post("plan", text="制作咖啡培训短片", token="serving-001").json()["id"]
        c.post(key + "/confirm")
        assert c.post(key + "/execute").status_code == 200
        path = key + "/model-review"

        def request():
            r = c.post(path, line=2, claim="冲泡前不需要清洗器具")
            assert r.status_code == 200, r.text
            return r.json()

        from project_pool import pool
        import time

        def batch(n):
            barrier = threading.Barrier(n)

            def simultaneous(i):
                barrier.wait()
                return request()

            with concurrent.futures.ThreadPoolExecutor(max_workers=n) as executor:
                start = time.monotonic()
                rows = list(executor.map(simultaneous, range(n)))
                elapsed = time.monotonic() - start
            assert all(x["state"] == "ready" for x in rows), rows
            return dict(
                seconds=round(elapsed, 3),
                per_min=round(n * 60 / elapsed, 2),
                requests=[
                    {
                        k: x[k]
                        for k in (
                            "worker",
                            "queue_ms",
                            "latency_ms",
                            "peak_mib",
                            "cold",
                            "cpu_ms",
                        )
                    }
                    for x in rows
                ],
            )

        warm = batch(len(pool.workers))
        trials = [batch(4) for _ in range(3)]
        assert all(not x["cold"] for t in trials for x in t["requests"])
        return dict(pool=pool.snapshot(), warmup=warm, trials=trials)
    finally:
        pool.close()
        c.doCleanups()


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
