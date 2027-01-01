"""Local service experiment with an isolated demo employee, never a live tenant."""

import json, threading, concurrent.futures
import os

if __name__ == "__main__":
    os.environ.update(PREVIEW_REVIEW_QUEUE="0", PREVIEW_REVIEW_WORKERS="1")
from test_project_center import Center
from project_inference import service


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

        barrier = threading.Barrier(4)

        def simultaneous(i):
            barrier.wait()
            return request()

        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
            rows = list(pool.map(simultaneous, range(4)))
        assert sorted(r["state"] for r in rows) == ["busy"] * 3 + ["ready"], rows
        for i in range(3):
            rows.append(request())
        service.proc.kill()
        service.proc.wait()
        rows.append(request())
        assert rows[-1]["cold"] and all(r["state"] == "ready" for r in rows[-4:])
        assert (
            c.post(
                key + "/feedback", category="source", note="测试复核后修改"
            ).status_code
            == 200
        )
        c.login("lead", "cafe-summer")
        report = c.get("catalog/model-reviews").json()
        assert report["jobs"] == 1 and report["feedback"] == {"rework": 1}
        return dict(
            metrics=report,
            requests=[
                {
                    k: v
                    for k, v in x.items()
                    if k
                    in (
                        "state",
                        "cold",
                        "latency_ms",
                        "cpu_ms",
                        "peak_mib",
                        "timings",
                        "nli",
                    )
                }
                for x in rows
            ],
        )
    finally:
        service.close()
        c.doCleanups()


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
