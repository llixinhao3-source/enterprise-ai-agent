"""Local tool agents. All writes share a single SQLite transaction."""

import argparse
import json
import sqlite3
from urllib.request import Request, urlopen

import governance
import workflows
import workspace
from business.actions import SCHEMA, TOOLS, note, report, ticket

__all__ = [
    "SCHEMA",
    "TOOLS",
    "connect",
    "decide",
    "infer",
    "note",
    "record",
    "report",
    "submit",
    "ticket",
]


def connect(path):
    db = sqlite3.connect(path)
    db.executescript(
        workspace.SCHEMA
        + workflows.SCHEMA
        + SCHEMA
        + """
    CREATE TABLE IF NOT EXISTS jobs(id INTEGER PRIMARY KEY, body TEXT, action TEXT,
      status TEXT, result TEXT, created DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS events(job INTEGER, agent TEXT, detail TEXT,
      created DEFAULT CURRENT_TIMESTAMP);
    """
    )
    return db


def infer(model, prompt, choices, usage=None):
    body = {
        "model": model,
        "prompt": prompt,
        "stream": False,
        "format": {
            "type": "object",
            "properties": {"decision": {"type": "string", "enum": choices}},
            "required": ["decision"],
        },
        "options": {"temperature": 0},
    }
    req = Request(
        "http://127.0.0.1:11434/api/generate",
        json.dumps(body).encode(),
        {"Content-Type": "application/json"},
    )
    with urlopen(req, timeout=90) as response:
        result = json.load(response)
        value = json.loads(result["response"])["decision"]
        if usage is not None:
            usage.append(
                {
                    "kind": "generation",
                    "model": model,
                    "input": result.get("prompt_eval_count"),
                    "output": result.get("eval_count"),
                    "calls": 1,
                }
            )
    if value not in choices:
        raise ValueError("Unexpected response")
    return value


def submit(db, text, model=None, action=None):
    if not text.strip() or len(text) > 4000:
        raise ValueError("Expected 1–4000 characters")
    catalog = str({k: v[0] for k, v in TOOLS.items()})
    if model:
        action = infer(
            model,
            f"按意图分类，只返回工具英文名称。工具表{catalog} 请求 {text}",
            list(TOOLS) + ["skip"],
        )
    elif action not in TOOLS:
        raise ValueError("Choose a registered tool")
    verdict = "pass" if action in TOOLS else "hold"
    if model and verdict == "pass":
        verdict = infer(
            model,
            f"判断是否匹配，匹配输出pass，不匹配输出hold。工具 {action} 定义 {TOOLS[action][0]}。"
            f"仅当符合以下请求且意图明确才选pass，否则hold。请求 {text}",
            ["pass", "hold"],
        )
    return record(db, text, action, verdict)


def record(db, text, action, verdict, plan=None, context=None, request_id=None):
    with db:
        db.execute("BEGIN IMMEDIATE")
        if request_id:
            prior = db.execute(
                "SELECT job FROM receipts WHERE request=?", (request_id,)
            ).fetchone()
            if prior:
                return prior[0]
        if plan:
            workflows.check(db, plan[1])
        job = db.execute(
            "INSERT INTO jobs(body,action,status) VALUES (?,?,?)",
            (text, action, "pending" if verdict == "pass" else "held"),
        ).lastrowid
        if plan:
            db.execute(
                "INSERT INTO plans VALUES(?,?,?)", (job, plan[0], json.dumps(plan[1]))
            )
        governance.register(
            db,
            job,
            plan[0] if plan else None,
            "pending" if verdict == "pass" else "held",
            request_id,
        )
        if request_id:
            db.execute("INSERT INTO receipts VALUES(?,?)", (request_id, job))
        if context and context.get("thread"):
            db.execute(
                "INSERT INTO messages VALUES(?,?,?)", (job, plan[0], context["thread"])
            )
        if context:
            db.execute(
                "INSERT INTO context VALUES(?,?)",
                (job, json.dumps(context, ensure_ascii=False)),
            )
            db.execute(
                "INSERT INTO events(job,agent,detail) VALUES(?,?,?)",
                (job, "retriever", context["citation"] or "no match"),
            )
        db.executemany(
            "INSERT INTO events(job,agent,detail) VALUES (?,?,?)",
            [(job, "planner", action), (job, "reviewer", verdict)],
        )
    return job


def decide(db, job, approve):
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT body,action,status FROM jobs WHERE id=?", (job,)
        ).fetchone()
        if not row or row[2] != "pending":
            raise ValueError("Not pending")
        if not governance.vote(db, job, approve):
            return None
        text, action, _ = row
        plan = workflows.history(db, job)
        if approve and plan:
            db.execute(
                "INSERT INTO events(job,agent,detail) VALUES(?,?,?)",
                (job, "reviewer", "approved"),
            )
            return workflows.execute(db, job, text, plan["steps"], 1)
        if approve:
            workflows.check(db, [(action, 0)])
        result = TOOLS[action][1](db, text) if approve else None
        status = "done" if approve else "rejected"
        db.execute(
            "UPDATE jobs SET status=?,result=? WHERE id=?",
            (status, json.dumps(result), job),
        )
        db.execute(
            "INSERT INTO events(job,agent,detail) VALUES (?,?,?)",
            (job, "executor", status),
        )
        return result


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("cmd", choices=["submit", "list", "approve", "reject", "audit"])
    p.add_argument("value", nargs="?", default="")
    p.add_argument("--db", default="tasks.db")
    group = p.add_mutually_exclusive_group()
    group.add_argument("--tool", choices=TOOLS)
    group.add_argument("--model")
    a = p.parse_args()
    db = connect(a.db)
    if a.cmd == "submit":
        print(submit(db, a.value, a.model, a.tool))
    elif a.cmd in ("list", "audit"):
        for row in db.execute(
            "SELECT * FROM jobs" if a.cmd == "list" else "SELECT * FROM events"
        ):
            print(row)
    else:
        print(decide(db, int(a.value), a.cmd == "approve"))
