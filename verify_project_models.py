"""Integration test for two real local checkpoints. No remote inference."""

import json, os, subprocess, sys
from pathlib import Path


def check(folder):
    assert Path(os.environ["PREVIEW_BGE"]).is_dir()
    runner = subprocess.Popen(
        [
            os.environ.get("PREVIEW_PYTHON", sys.executable),
            "verify_preview_model.py",
            folder,
            "--serve",
        ],
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        port = int(runner.stdout.readline())
        os.environ["OLLAMA_LOCAL_PORT"] = str(port)
        from test_project_center import Center

        c = Center("test_model")
        c.setUp()
        try:
            os.environ.update(
                OLLAMA_LOCAL_PORT=str(port),
                INFERENCE_TIMEOUT_SECONDS="60",
                MODEL_ROUTES=json.dumps(
                    {
                        "planner": [
                            dict(model=x, protocol="ollama")
                            for x in ["simulate-busy", "Qwen2.5-0.5B-Instruct"]
                        ]
                    }
                ),
            )
            c.login("lead", "cafe-summer")
            cfg = c.get("catalog/info").json()
            probe = c.post("catalog/models/planner")
            assert probe.status_code == 200, probe.text
            request = dict(
                name="短片助手",
                expected=cfg["expected"],
                profiles=cfg["profiles"],
                sources=cfg["sources"],
                tools=cfg["tools"],
                model="planner",
                review=False,
                review_model=True,
                transitions=True,
                stages=["focus", "inspect", "search"],
            )
            assert (
                c.client.put("/projects/catalog/assistant", json=request).status_code
                == 200
            )
            c.login(project="cafe-summer")
            report = []
            for i, (text, expected) in enumerate(
                [
                    ("做条咖啡视频，给刚入职的店员讲操作步骤", "training"),
                    ("咖啡视频给顾客介绍这季刚推出的饮品", "launch"),
                ]
            ):
                result = c.post(
                    "plan", text=text, assistant="短片助手", token=f"integration-{i}"
                )
                assert result.status_code == 200, result.text[:150]
                job = result.json()
                plan = job["plan"]
                route = plan["routing"]
                assert route["via"] == "model" and route["template"] == expected, route
                assert route["usage"][0]["refused"][0]["status"] == 429
                assert len(plan["refs"]) == 2 and all(
                    r["engine"] == "bge-zh" for r in plan["refs"]
                )
                key = job["id"]
                assert c.post(key + "/confirm").json()["status"] == "review"
                assert c.post(key + "/execute").status_code == 409
                c.login("amy", "cafe-summer")
                assert c.vote(key).json()["status"] == "queued"
                c.login(project="cafe-summer")
                finished = c.post(key + "/execute").json()
                assert (
                    finished["status"] == "done"
                    and finished["receipt"]["frames"] == 360
                )
                report.append(
                    dict(
                        text=text,
                        expected=expected,
                        routing=route,
                        refs=plan["refs"],
                        approval=finished["decision"]["reviewer"],
                        frames=360,
                    )
                )
            print(json.dumps(report, ensure_ascii=False, indent=2))
        finally:
            c.doCleanups()
    finally:
        runner.terminate()
        runner.wait(timeout=10)


if __name__ == "__main__":
    check(sys.argv[1])
