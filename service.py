import json
import workflows
import os
import subprocess
import sys
from contextlib import closing
from pathlib import Path
from runtime import connect, record, decide, TOOLS

ROOT = Path(__file__).parent
SCENARIOS = json.loads((ROOT / "business/scenarios.json").read_text())


def database():
    return closing(connect(os.getenv("TASK_DB", "tasks.db")))


def dispatch(role, payload):
    result = subprocess.run(
        [sys.executable, str(ROOT / "worker.py"), role],
        input=json.dumps(payload),
        text=True,
        capture_output=True,
        check=True,
        timeout=100,
    )
    return json.loads(result.stdout)


def propose(scenario, text, extra=()):
    if scenario not in SCENARIOS or not 1 <= len(text.strip()) <= 4000:
        raise ValueError("未知流程或无效输入")
    steps = workflows.prepare(scenario, SCENARIOS[scenario]["tool"], extra)
    data = dict(policy=SCENARIOS[scenario], text=text)
    data["plan"] = dispatch("planner", data)
    verdict = dispatch("reviewer", data)
    action = data["plan"]["tool"]
    if action not in TOOLS or action != data["policy"]["tool"]:
        raise ValueError("动作不匹配")
    with database() as db:
        return record(db, text, action, verdict, (scenario, steps))


def inspect_job(job):
    with database() as db:
        row = db.execute(
            "SELECT body,action,status,result FROM jobs WHERE id=?", (job,)
        ).fetchone()
        if not row:
            raise ValueError("找不到任务")
        log = db.execute(
            "SELECT agent,detail FROM events WHERE job=? ORDER BY rowid", (job,)
        )
        return dict(
            id=job,
            text=row[0],
            action=row[1],
            status=row[2],
            result=row[3],
            events=[list(event) for event in log],
            **workflows.history(db, job),
        )


def review(job, approved):
    with database() as db:
        decide(db, job, approved)
    return inspect_job(job)
