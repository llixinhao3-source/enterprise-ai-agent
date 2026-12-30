"""Task-scoped evidence. Feedback is append-only and never authorizes an action."""

import json
import sqlite3
import time
from collections import Counter
from contextlib import suppress
from decimal import Decimal
from pathlib import Path

import governance

LABELS = json.loads((Path(__file__).parent / "business/feedback.json").read_text())
SCHEMA = """
CREATE TABLE IF NOT EXISTS planning_failures(owner TEXT,stage TEXT,error_type TEXT,ms REAL,at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS feedback(job INTEGER, revision INTEGER, label TEXT NOT NULL,
 correction TEXT NOT NULL, at TEXT DEFAULT CURRENT_TIMESTAMP, PRIMARY KEY(job,revision));
CREATE TABLE IF NOT EXISTS tool_trace(job INTEGER, attempt INTEGER, ordinal INTEGER,
 tool TEXT, outcome TEXT, ms REAL, PRIMARY KEY(job,attempt,ordinal));
"""


class Trace:
    def __init__(self, database):
        self.database = database
        self.start = time.perf_counter()
        self.stages = []

    def call(self, fn, role, data):
        start = time.perf_counter()
        try:
            result = fn(role, data)
        except Exception as error:
            # Keep the original failure, even when the telemetry store is unavailable.
            with suppress(sqlite3.Error), self.database() as db, db:
                db.execute(
                    "INSERT INTO planning_failures(owner,stage,error_type,ms) VALUES(?,?,?,?)",
                    (
                        governance.owner(),
                        role,
                        type(error).__name__,
                        round((time.perf_counter() - start) * 1000, 2),
                    ),
                )
            raise
        elapsed = time.perf_counter() - start
        self.stages.append(
            {
                "stage": role,
                "offset_ms": round(1000 * (start - self.start), 2),
                "ms": round(1000 * elapsed, 2),
                "usage": result.get("usage", []),
            }
        )
        return result

    def finish(self):
        return {
            "planning_ms": round(1000 * (time.perf_counter() - self.start), 2),
            "stages": self.stages,
        }


def category(status, ctx):
    """Operational signals, not ground truth."""
    if status == "failed":
        return "工具执行失败"
    if status == "rejected":
        return "审批退回"
    if status != "held":
        return None
    if ctx.get("question"):
        return "信息待补充"
    if ctx.get("audit") and not ctx["audit"]["pass"]:
        return "计划冲突"
    if (ctx.get("routing") or {}).get("path") == "manual":
        return "人工核实"
    if (ctx.get("intent") or {}).get("intent") == "pause":
        return "规则暂停"
    if ctx.get("selection"):
        return "模型暂停"
    if "citation" in ctx and not ctx.get("citation"):
        return "依据缺失"
    return "其他暂停"


def feedback(db, job, expected, label, correction):
    correction = correction.strip()
    if label not in LABELS or (label != "correct" and not correction):
        raise ValueError("请选有效类别，偏差需说明预期处理方式")
    with db:
        db.execute("BEGIN IMMEDIATE")
        if not db.execute("SELECT 1 FROM jobs WHERE id=?", (job,)).fetchone():
            raise ValueError("找不到任务")
        governance.independent(governance.snapshot(db, job))
        n = db.execute(
            "SELECT coalesce(max(revision),0) FROM feedback WHERE job=?", (job,)
        ).fetchone()[0]
        if n != expected:
            raise ValueError("反馈已更新，请重新查询任务")
        db.execute(
            "INSERT INTO feedback(job,revision,label,correction) VALUES(?,?,?,?)",
            (job, n + 1, label, correction),
        )
        governance.log(db, "feedback", job, revision=n + 1, label=label)
    return {"revision": n + 1}


def detail(db, job):
    row = db.execute(
        "SELECT j.status,c.payload FROM jobs j LEFT JOIN context c ON j.id=c.job WHERE j.id=?",
        (job,),
    ).fetchone()
    if not row:
        raise ValueError("找不到任务")
    governance.snapshot(db, job)
    ctx = json.loads(row[1] or "{}") or {}
    trail = [
        {"at": at, "action": action, "status": json.loads(body).get("status")}
        for at, action, body in db.execute(
            "SELECT at,action,detail FROM audit WHERE job=? ORDER BY seq", (job,)
        )
    ]
    tools = [
        {"attempt": n, "tool": name, "outcome": outcome, "ms": ms}
        for n, name, outcome, ms in db.execute(
            "SELECT attempt,tool,outcome,ms FROM tool_trace WHERE job=? ORDER BY attempt,ordinal",
            (job,),
        )
    ]
    history = [
        {"revision": n, "label": label, "correction": text, "at": at}
        for n, label, text, at in db.execute(
            "SELECT revision,label,correction,at FROM feedback WHERE job=? ORDER BY revision DESC",
            (job,),
        )
    ]
    return {
        "job": job,
        "receipts": [
            {"tool": name, "revision": rev, "day": day}
            for name, rev, day in db.execute(
                "SELECT name,revision,day FROM tool_receipt WHERE job=? ORDER BY rowid",
                (job,),
            )
        ],
        "signal": category(row[0], ctx),
        "trace": ctx.get("trace"),
        "parent": ctx.get("parent"),
        "routing": ctx.get("routing"),
        "trail": trail,
        "tools": tools,
        "feedback": history,
        "labels": LABELS,
    }


def report(db, cohort, params):
    signals = Counter()
    labels = Counter()
    times = []
    fees = Decimal(0)
    unpriced = 0
    samples = []
    query = (
        """SELECT j.id,j.status,c.payload,
      (SELECT label FROM feedback WHERE job=j.id ORDER BY revision DESC LIMIT 1)
      FROM jobs j LEFT JOIN context c ON c.job=j.id WHERE """
        + cohort
        + " ORDER BY j.id DESC"
    )
    for job, status, payload, label in db.execute(query, params):
        ctx = json.loads(payload or "{}") or {}
        signal = category(status, ctx)
        if signal:
            signals[signal] += 1
        if label:
            labels[LABELS[label]] += 1
        if len(samples) < 8 and ((label and label != "correct") or signal):
            samples.append([job, LABELS[label] if label else signal])
        if ctx.get("trace"):
            times.append(ctx["trace"]["planning_ms"])
        for u in ctx.get("usage", []):
            if u.get("estimated_cny") is None:
                unpriced += u.get("calls", 1)
            else:
                fees += Decimal(u["estimated_cny"])
    failed_stages = list(
        db.execute(
            "SELECT stage,error_type,count(*) FROM planning_failures WHERE (?='' OR owner=?) AND at BETWEEN ? AND ? GROUP BY stage,error_type ORDER BY count(*) DESC",
            params,
        )
    )
    times.sort()
    return {
        "failed_stages": failed_stages,
        "signals": signals,
        "labels": labels,
        "reviewed": sum(labels.values()),
        "aligned": labels[LABELS["correct"]],
        "samples": samples,
        "traced": len(times),
        "p95_ms": times[(95 * len(times) - 1) // 100] if times else None,
        "priced_cny": str(fees),
        "unpriced": unpriced,
    }
