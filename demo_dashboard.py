"""Local fixture. All example counts, timings and usage are synthetic."""

import json
import os
import tempfile
from datetime import UTC, datetime, timedelta
from pathlib import Path

import budget
import service


def seed(db):
    now = datetime.now(UTC).replace(microsecond=0)
    scenarios = list(service.SCENARIOS)
    budget.configure(db, 0, "100", "0.2")
    for day, count in enumerate([14, 20, 11, 18, 9, 16, 10, 4]):
        for i in range(count):
            scenario = scenarios[(i + day) % len(scenarios)]
            spec = service.SCENARIOS[scenario]
            state = "done" if i >= 3 or day >= 3 else ["pending", "held", "failed"][i]
            if i == 4:
                state = "rejected"
            created = (now - timedelta(days=day)).isoformat(sep=" ")
            job = db.execute(
                "INSERT INTO jobs(body,action,status,created) VALUES(?,?,?,?)",
                (spec["example"], spec["tool"], state, created),
            ).lastrowid
            db.execute(
                "INSERT INTO plans VALUES(?,?,?)",
                (job, scenario, '[["' + spec["tool"] + '",1]]'),
            )
            usage = {
                "kind": "generation",
                "model": "fixture",
                "input": 300 + i,
                "output": 30,
                "calls": 1,
                "estimated_cny": "0.02",
            }
            context = {
                "usage": [usage],
                "method": "模拟",
                "citation": None,
                "source": None,
                "branch": None,
                "memory": [],
                "reason": "模拟资料缺失" if state == "held" else "",
            }
            db.execute("INSERT INTO context VALUES(?,?)", (job, json.dumps(context)))
            month = (now - timedelta(days=day) + timedelta(hours=8)).strftime("%Y-%m")
            db.execute(
                "INSERT INTO model_ledger(period,stage,reserved,charged) VALUES(?,?,?,?)",
                (month, "reviewer", 200000, 20000),
            )
            if state in ("done", "failed"):
                failed = state == "failed" or i == 5
                for seq in range(1, 3 if failed and state == "done" else 2):
                    ok = not failed or seq == 2
                    db.execute(
                        "INSERT INTO attempts VALUES(?,?,?,?,?,?)",
                        (
                            job,
                            seq,
                            int(ok),
                            8 + i,
                            1,
                            "模拟成功" if ok else "模拟故障 / TimeoutError",
                        ),
                    )
    db.commit()


if __name__ == "__main__":
    import uvicorn

    from api import app

    app.state.synthetic = True
    if any(
        k in os.environ
        for k in (
            "WORKFLOW_MEMBERS",
            "WORKFLOW_SPACES",
            "WORKFLOW_ADMIN",
            "WORKFLOW_REVIEWER",
            "WORKFLOW_SUBMITTER",
        )
    ):
        raise SystemExit("请在未配置角色变量的独立终端启动临时演示。")
    with tempfile.TemporaryDirectory() as tmp:
        os.environ.update(
            TASK_DB=str(Path(tmp) / "demo.db"),
            QUEUE_DSN="",
            AGENT_RAG="tags",
            LOCAL_MODEL="",
        )
        with service.database() as db:
            seed(db)
        uvicorn.run(app, host="127.0.0.1", port=18160)
