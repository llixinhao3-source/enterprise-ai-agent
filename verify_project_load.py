"""Loopback HTTP benchmark. Requires dedicated empty PostgreSQL and Redis."""

from concurrent.futures import ThreadPoolExecutor
import os, sys, socket, time, tempfile, json, subprocess, threading, statistics, math
from pathlib import Path
import httpx, redis, psycopg, uvicorn
from fastapi import FastAPI


def main(qwen, bge, mode="load"):
    if os.getenv("PREVIEW_TEST_DATABASE") != "disposable":
        raise RuntimeError("disposable database required")
    with psycopg.connect(os.environ["PREVIEW_PG"]) as db:
        assert not db.execute(
            "SELECT 1 FROM pg_namespace WHERE nspname LIKE 'preview_%'"
        ).fetchone()
    assert redis.Redis.from_url(os.environ["PREVIEW_REDIS"]).dbsize() == 0
    proc = subprocess.Popen(
        [
            os.environ.get("PREVIEW_PYTHON", sys.executable),
            "verify_preview_model.py",
            qwen,
            "--serve",
            "--bge",
            bge,
        ],
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        os.environ.update(
            OLLAMA_LOCAL_PORT=str(int(proc.stdout.readline())),
            INFERENCE_TIMEOUT_SECONDS="60",
        )
        from verify_reliability import isolated, SPACES
        import preview_project as project

        with isolated() as people, tempfile.TemporaryDirectory() as tmp:
            policy = json.loads(Path("business/preview_project.json").read_text())
            policy["routing"]["monthly"] = 7 if mode == "load" else 100
            if mode == "--baseline":
                policy["routing"].pop("quality")
            path = Path(tmp) / "policy.json"
            path.write_text(json.dumps(policy))
            os.environ.update(
                PREVIEW_POLICY=str(path),
                PREVIEW_MODEL="auto",
                MODEL_ROUTES=json.dumps(
                    {
                        k: [dict(protocol="ollama", model=m)]
                        for k, m in [
                            ("semantic", "bge-small-zh-v1.5"),
                            ("planner", "Qwen2.5-0.5B-Instruct"),
                        ]
                    }
                ),
            )
            app = FastAPI()
            app.include_router(project.router)
            sock = socket.socket()
            sock.bind(("127.0.0.1", 0))
            server = uvicorn.Server(
                uvicorn.Config(app, log_level="error", access_log=False)
            )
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

                    def call(user, route, data=None):
                        headers = {
                            "Authorization": "Bearer "
                            + next(iter(people[SPACES[0]][user].values()))
                        }
                        return c.request(
                            "POST" if data is not None else "GET",
                            route,
                            json=data,
                            headers=headers,
                        )

                    for k in ("planner", "semantic"):
                        call("lead", "catalog/models/" + k, {}).raise_for_status()

                    if mode in ("--evaluate", "--baseline"):
                        import csv

                        results = []
                        before = (
                            call("lead", "catalog/models")
                            .raise_for_status()
                            .json()["calls"]
                        )
                        with open("business/project_routes.tsv") as src:
                            for i, row in enumerate(
                                csv.DictReader(src, delimiter="\t")
                            ):
                                res = call(
                                    "sam",
                                    "plan",
                                    dict(token=f"route-{i:05d}", text=row["text"]),
                                )
                                if res.status_code == 422:
                                    detail = res.json()["detail"]
                                    entry = dict(row, actual="clarify")
                                    if isinstance(detail, dict) and detail.get(
                                        "request_id"
                                    ):
                                        trace = (
                                            call(
                                                "lead",
                                                "catalog/traces/"
                                                + detail["request_id"],
                                            )
                                            .raise_for_status()
                                            .json()
                                        )
                                        entry.update(
                                            selection=trace["credit"],
                                            model=trace["usage"][0]["model"],
                                            reason=trace["usage"][0]["gate"]["result"],
                                        )
                                    results.append(entry)
                                    continue
                                routing = res.raise_for_status().json()["plan"][
                                    "routing"
                                ]
                                selection = routing["selection"]
                                assert (
                                    selection["alias"] == routing["usage"][0]["alias"]
                                )
                                results.append(
                                    dict(
                                        row,
                                        actual=routing["template"],
                                        selection=selection,
                                        model=routing["usage"][0]["model"],
                                    )
                                )
                        after = (
                            call("lead", "catalog/models")
                            .raise_for_status()
                            .json()["calls"]
                        )
                        spent = (
                            call("lead", "catalog/models")
                            .raise_for_status()
                            .json()["budget"]["used"]
                        )
                        assert after - before == sum("selection" in r for r in results)
                        assert spent == sum(
                            r.get("selection", {}).get("units", 0) for r in results
                        )
                        print(
                            json.dumps(
                                dict(
                                    mode=mode,
                                    calls_excluding_probes=after - before,
                                    correct=sum(
                                        x["actual"] == x["expected"] for x in results
                                    ),
                                    total=len(results),
                                    results=results,
                                    budget=call("lead", "catalog/models").json()[
                                        "budget"
                                    ],
                                    operations=call("lead", "catalog/outcomes")
                                    .raise_for_status()
                                    .json()["operations"],
                                ),
                                ensure_ascii=False,
                                indent=2,
                            )
                        )
                        return
                    if mode != "load":
                        raise ValueError(mode)

                    def send(i):
                        text = (
                            "做条咖啡视频，给刚入职的店员讲操作步骤"
                            if i == 0
                            else "咖啡视频给顾客介绍这季刚推出的饮品"
                        )
                        t = time.perf_counter()
                        res = call(
                            "sam", "plan", dict(token=f"load-{i:05d}", text=text)
                        )
                        return res, round((time.perf_counter() - t) * 1000)

                    warm = [send(i)[0].raise_for_status().json() for i in (0, 1)]
                    aliases = [x["plan"]["routing"]["usage"][0]["alias"] for x in warm]
                    assert aliases == ["planner", "semantic"], aliases
                    start = time.perf_counter()
                    with ThreadPoolExecutor(6) as pool:
                        burst = list(pool.map(send, range(2, 14)))
                    elapsed = time.perf_counter() - start
                    accepted = [r.json() for r, _ in burst if r.status_code == 200]
                    denied = sum(r.status_code == 429 for r, _ in burst)
                    balance = call("lead", "catalog/models").json()["budget"]
                    assert (
                        len(accepted) == 3 and denied == 9 and balance["used"] == 7
                    ), (balance, [r.status_code for r, _ in burst])
                    jobs = warm + accepted
                    for x in jobs:
                        call("sam", x["id"] + "/queue", {}).raise_for_status()
                    worker = subprocess.Popen([sys.executable, "preview_project.py"])
                    try:
                        start = time.perf_counter()
                        pending = {x["id"] for x in jobs}
                        while pending and time.perf_counter() - start < 120:
                            for key in list(pending):
                                row = call("sam", key).raise_for_status().json()
                                if row["status"] == "done":
                                    assert row["receipt"]["attempt"] == 1
                                    pending.remove(key)
                            time.sleep(0.15)
                        assert not pending
                        delivery = time.perf_counter() - start
                    finally:
                        worker.terminate()
                        worker.wait(timeout=10)

                    def ms(values):
                        return dict(
                            n=len(values),
                            median_ms=statistics.median(values),
                            p95_ms=sorted(values)[math.ceil(0.95 * len(values)) - 1],
                        )

                    print(
                        json.dumps(
                            dict(
                                concurrency=6,
                                warm_routes=aliases,
                                burst_seconds=round(elapsed, 2),
                                accepted=ms(
                                    [t for r, t in burst if r.status_code == 200]
                                ),
                                denied=ms(
                                    [t for r, t in burst if r.status_code == 429]
                                ),
                                budget=balance,
                                delivered=len(jobs),
                                queue_seconds=round(delivery, 2),
                            ),
                            indent=2,
                        )
                    )
            finally:
                server.should_exit = True
                thread.join(4)
    finally:
        proc.terminate()
        proc.wait(timeout=10)


if __name__ == "__main__":
    main(*sys.argv[1:])
