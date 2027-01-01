"""Ordered local actions share one SQLite transaction per attempt."""

import json
import time
from pathlib import Path

import connector_gateway
import governance
import handoff
import tool_gateway
from business.actions import TOOLS

RULES = json.loads(
    Path(__file__).with_name("business").joinpath("routes.json").read_text()
)
LIMIT = 3
SCHEMA = connector_gateway.SCHEMA + """
CREATE TABLE IF NOT EXISTS context(job INTEGER PRIMARY KEY, payload TEXT);
CREATE INDEX IF NOT EXISTS parent_job ON context(json_extract(payload,'$.parent'));
CREATE TABLE IF NOT EXISTS plans(job INTEGER PRIMARY KEY, scenario TEXT, steps TEXT);
CREATE TABLE IF NOT EXISTS disabled(name TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS attempts(job INTEGER, seq INTEGER, ok INTEGER, ms REAL, units INTEGER, detail TEXT, PRIMARY KEY(job,seq));
"""


def prepare(scenario, primary, extra):
    allowed = RULES["optional"].get(scenario, [])
    if (
        len(set(extra)) != len(extra)
        or primary in extra
        or any(k not in allowed for k in extra)
    ):
        raise ValueError("步骤重复或超出该场景允许范围")
    steps = [primary, *extra]
    if any(k not in TOOLS for k in steps):
        raise ValueError("未注册工具")
    return [[k, RULES["units"].get(k, 1)] for k in steps]


def disabled(db):
    return {row[0] for row in db.execute("SELECT name FROM disabled")}


def check(db, steps):
    off = disabled(db)
    if any(k in off or k not in TOOLS for k, _ in steps):
        raise ValueError("流程包含停用或未注册的工具")


def toggle(db, name, enabled):
    if name not in TOOLS:
        raise ValueError("未注册工具")
    with db:
        db.execute(
            "DELETE FROM disabled WHERE name=?"
            if enabled
            else "INSERT OR IGNORE INTO disabled VALUES(?)",
            (name,),
        )
        governance.log(db, "tool_changed", tool=name, enabled=enabled)
        db.execute(
            "INSERT INTO events VALUES(NULL,?,?,CURRENT_TIMESTAMP)",
            ("admin", name + (" enabled" if enabled else " disabled")),
        )


def history(db, job):
    row = db.execute("SELECT scenario,steps FROM plans WHERE job=?", (job,)).fetchone()
    if not row:
        return {}
    meta = db.execute("SELECT payload FROM context WHERE job=?", (job,)).fetchone()
    runs = db.execute(
        "SELECT seq,ok,ms,units,detail FROM attempts WHERE job=? ORDER BY seq", (job,)
    )
    return {
        "context": json.loads(meta[0]) if meta else None,
        "scenario": row[0],
        "steps": json.loads(row[1]),
        "attempts": [
            {"seq": n, "ok": bool(ok), "ms": ms, "units": u, "detail": d}
            for n, ok, ms, u, d in runs
        ],
        "limit": LIMIT,
    }


def execute(db, job, text, steps, seq):
    # Caller holds BEGIN IMMEDIATE. Keep the attempt log outside the savepoint.
    if seq > LIMIT:
        raise ValueError("重试次数已用完")
    runs = []
    invoke = tool_gateway.authorize(db, job, text, [k for k, _ in steps], runs)
    db.execute("SAVEPOINT writes")
    started = time.perf_counter()
    units = 0
    spans = []
    results = {}
    try:
        for name, cost in steps:
            units += cost
            begin = time.perf_counter()
            try:
                results[name] = invoke(name)
            finally:
                spans.append((name, round((time.perf_counter() - begin) * 1000, 3)))
        output = json.dumps(
            next(iter(results.values())) if len(steps) == 1 else results
        )
    except Exception as exc:  # noqa: BLE001 -- roll back the entire plugin attempt
        db.execute("ROLLBACK TO writes")
        status, detail, output = "failed", name + " / " + type(exc).__name__, None
    else:
        status, detail = "done", " → ".join(results)
    db.execute("RELEASE writes")
    ms = round((time.perf_counter() - started) * 1000, 3)
    db.execute(
        "INSERT INTO attempts VALUES(?,?,?,?,?,?)",
        (job, seq, status == "done", ms, units, detail),
    )
    for index, (tool, duration) in enumerate(spans, 1):
        outcome = (
            "done"
            if status == "done"
            else "failed"
            if index == len(spans)
            else "rolled_back"
        )
        db.execute(
            "INSERT INTO tool_trace VALUES(?,?,?,?,?,?)",
            (job, seq, index, tool, outcome, duration),
        )
    db.execute("UPDATE jobs SET status=?,result=? WHERE id=?", (status, output, job))
    db.execute(
        "INSERT INTO events(job,agent,detail) VALUES(?,?,?)",
        (job, "executor", status + " · " + detail),
    )
    governance.log(
        db,
        "executed",
        job,
        attempt=seq,
        sandbox=runs,
        result=detail,
        duration_ms=ms,
        status=status,
        steps=[s[0] for s in steps],
        units=units,
    )
    if status == "done":
        connector_gateway.enqueue(db, job)
    return json.loads(output) if output else None


def retry(db, job, revision=None, checkpoint=None):
    with tool_gateway.transaction(db, job):
        row = db.execute(
            "SELECT body FROM jobs WHERE id=? AND status='failed'", (job,)
        ).fetchone()
        if not row:
            raise ValueError("仅允许重试已批准且失败的任务")
        governance.independent(governance.snapshot(db, job))
        governance.log(db, "retry", job)
        if p := handoff.guard(db, job, revision, checkpoint):
            return handoff.resume(db, p, "retry")
        plan = history(db, job)
        execute(db, job, row[0], plan["steps"], len(plan["attempts"]) + 1)


def stats(db):
    n, ok, ms, units = db.execute(
        "SELECT count(*),sum(ok),avg(ms),sum(units) FROM attempts"
    ).fetchone()
    return {
        "attempts": n,
        "success": ok or 0,
        "rate": round(ok / n * 100, 1) if n else None,
        "mean_ms": round(ms, 3) if n else None,
        "units": units or 0,
    }
