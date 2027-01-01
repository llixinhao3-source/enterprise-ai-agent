"""Local tool agents. All writes share a single SQLite transaction."""

import argparse
import json
import sqlite3

import delivery_queue
import file_tools
import governance
import handoff
import library
import model_checks
import model_gateway
import monthly
import production
import resource_center
import sandbox
import strategy
import tool_gateway
import workflows
import workspace
from business.actions import SCHEMA, TOOLS, note, report, ticket
from model_gateway import open_local as urlopen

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
    db = sqlite3.connect(path, check_same_thread=False)
    db.executescript(
        production.SCHEMA
        + resource_center.SCHEMA
        + model_checks.SCHEMA
        + monthly.SCHEMA
        + library.SCHEMA
        + file_tools.SCHEMA
        + delivery_queue.SCHEMA
        + handoff.SCHEMA
        + workspace.SCHEMA
        + workflows.SCHEMA
        + SCHEMA
        + """
    CREATE TABLE IF NOT EXISTS jobs(id INTEGER PRIMARY KEY, body TEXT, action TEXT,
      status TEXT, result TEXT, created DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS planning_calls(job INTEGER PRIMARY KEY, ids TEXT NOT NULL);
    CREATE TABLE IF NOT EXISTS events(job INTEGER, agent TEXT, detail TEXT,
      created DEFAULT CURRENT_TIMESTAMP);
    """
    )
    return db


def infer(model, prompt, choices, usage=None):
    return model_gateway.generate(model, prompt, choices, usage, opener=urlopen)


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
        return record_locked(db, text, action, verdict, plan, context, request_id)


def record_locked(db, text, action, verdict, plan=None, context=None, request_id=None):
    if not db.in_transaction:
        raise RuntimeError("Task creation requires a transaction")
    if request_id:
        prior = db.execute(
            "SELECT job FROM receipts WHERE request=?", (request_id,)
        ).fetchone()
        if prior:
            return prior[0]
    required=(context or {}).get("studio", (context or {}).get("delivery", {})).get("approvals")
    if plan and strategy.SCENES.get(plan[0],{}).get("named") and not governance.owner():
        raise ValueError("此场景仅允许具名成员提交并会签")
    if strategy.risk(text):
        required=max(required or 0,strategy.RULES["min_reviews"])
        if not governance.owner():
            raise ValueError("敏感请求仅允许具名成员提交并会签")
    if plan:
        workflows.check(db, plan[1])
    job = db.execute(
        "INSERT INTO jobs(body,action,status) VALUES (?,?,?)",
        (text, action, "pending" if verdict == "pass" else "held"),
    ).lastrowid
    if context and "_planning_calls" in context:
        context = context.copy()
        db.execute(
            "INSERT INTO planning_calls VALUES(?,?)",
            (job, json.dumps(context.pop("_planning_calls"))),
        )
    sample = ((context or {}).get("selection") or {}).get("rollout")
    if sample:
        if sample["candidate"] and not db.execute(
            "SELECT 1 FROM trials WHERE id=? AND state='active'", (sample["trial"],)
        ).fetchone():
            raise ValueError("灰度已结束，请用当前版本重新提交")
        if not db.execute(
            "UPDATE comparisons SET job=? WHERE id=? AND trial=? AND job IS NULL",
            (job,sample["sample"],sample["trial"]),
        ).rowcount:
            raise ValueError("对照记录无效")
    tool_gateway.bind_executor(db, job)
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
        required=required,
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


def decide(db, job, approve, revision=None, checkpoint=None):
    with tool_gateway.transaction(db, job):
        row = db.execute(
            "SELECT body,action,status FROM jobs WHERE id=?", (job,)
        ).fetchone()
        if not row or row[2] != "pending":
            raise ValueError("Not pending")
        packet = handoff.guard(db, job, revision, checkpoint)
        if packet and approve and packet["phase"] != "approval":
            raise ValueError("请先等待执行端清单")
        if approve:
            tool_gateway.check_people(db, job)
        if not governance.vote(db, job, approve):
            return None
        if packet:
            return handoff.resume(db, packet, "approve" if approve else "reject")
        text, action, _ = row
        plan = workflows.history(db, job)
        if approve and plan:
            db.execute(
                "INSERT INTO events(job,agent,detail) VALUES(?,?,?)",
                (job, "reviewer", "approved"),
            )
            return workflows.execute(db, job, text, plan["steps"], 1)
        result = None
        if approve:
            if sandbox.mode() == "docker":
                return workflows.execute(db, job, text, [[action, 1]], 1)
            invoke = tool_gateway.authorize(db, job, text, [action])
            result = invoke(action)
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
