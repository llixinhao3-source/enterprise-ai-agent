"""Durable post-approval delivery. One queue per department, local host clock."""

import json
import time
from contextlib import contextmanager
from decimal import Decimal

import governance
import handoff
import tool_gateway

SCHEMA = """
CREATE TABLE IF NOT EXISTS deliveries(
 job INTEGER PRIMARY KEY, revision INTEGER, checkpoint TEXT, priority INTEGER, preferred TEXT,
 created REAL, state TEXT, worker TEXT DEFAULT '', generation INTEGER DEFAULT 0,
 expires REAL, started REAL, finished REAL, reason TEXT DEFAULT '');
CREATE INDEX IF NOT EXISTS ready_delivery ON deliveries(state,priority DESC,created,job);
CREATE TABLE IF NOT EXISTS runners(name TEXT PRIMARY KEY, seen REAL, expires REAL);
"""
TTL = 15
PREFERENCE = 5


@contextmanager
def write(db):
    with db:
        db.execute("BEGIN IMMEDIATE")
        yield time.time()


def info(db, job):
    cur = db.execute(
        """SELECT priority,preferred,state,worker,generation,expires,reason
 FROM deliveries WHERE job=?""",
        (job,),
    )
    row = cur.fetchone()
    return dict(zip([c[0] for c in cur.description], row, strict=True)) if row else None


def enqueue(db, job, request):
    with tool_gateway.transaction(db, job):
        now = time.time()
        p = handoff.guard(db, job, request.execution_revision, request.checkpoint)
        if not p or p["phase"] != "approval":
            raise ValueError("请先完成预检")
        status = db.execute("SELECT status FROM jobs WHERE id=?", (job,)).fetchone()[0]
        if status != "pending":
            raise ValueError("任务已处理")
        approval = governance.snapshot(db, job)
        if approval["approved"] + 1 != approval["required"]:
            raise ValueError("仅最后一位审批人可调度")
        tool_gateway.check_people(db, job)
        if not governance.vote(db, job, True):
            raise ValueError("尚未完成会签")
        db.execute(
            """INSERT INTO deliveries(job,revision,checkpoint,priority,preferred,created,state)
 VALUES(?,?,?,?,?,?,'waiting')""",
            (
                job,
                p["revision"],
                p["checkpoint"],
                request.priority,
                request.preferred,
                now,
            ),
        )
        db.execute("UPDATE jobs SET status='queued' WHERE id=?", (job,))
        governance.log(
            db, "scheduled", job, priority=request.priority, preferred=request.preferred
        )


def reopen(db, job, request):
    with write(db) as now:
        governance.independent(governance.snapshot(db, job))
        handoff.guard(db, job, request.execution_revision, request.checkpoint)
        if not db.execute(
            """UPDATE deliveries SET state='waiting',reason='',worker='',created=?
   WHERE job=? AND generation=? AND state='blocked'""",
            (now, job, request.generation),
        ).rowcount:
            raise ValueError("请刷新调度状态")
        governance.log(db, "rescheduled", job)


def present(db, name, now, ttl):
    db.execute("INSERT OR REPLACE INTO runners VALUES(?,?,?)", (name, now, now + ttl))


def claim(db, name, ttl=TTL):
    with write(db) as now:
        present(db, name, now, ttl)
        row = db.execute(
            """SELECT job,generation FROM deliveries WHERE
  (state='waiting' AND (preferred='' OR preferred=? OR created<=?))
  OR (state='running' AND expires<=?)
  ORDER BY priority DESC,created,job LIMIT 1""",
            (name, now - PREFERENCE, now),
        ).fetchone()
        if not row:
            return None
        job, old = row
        db.execute(
            """UPDATE deliveries SET state='running',worker=?,generation=generation+1,
  expires=?,started=? WHERE job=?""",
            (name, now + ttl, now, job),
        )
        governance.log(db, "delivery_claim", job, worker=name, generation=old + 1)
        return job, name, old + 1


def check(db, ticket, now):
    row = db.execute(
        """SELECT revision,checkpoint FROM deliveries WHERE job=? AND worker=?
 AND generation=? AND state='running' AND expires>?""",
        (*ticket, now),
    ).fetchone()
    if not row:
        raise Stale("执行租约已过期")
    return row


class Stale(ValueError):
    pass


def beat(db, ticket, ttl=TTL):
    with write(db) as now:
        check(db, ticket, now)
        present(db, ticket[1], now, ttl)
        db.execute(
            "UPDATE deliveries SET expires=? WHERE job=?", (now + ttl, ticket[0])
        )


def execute(db, ticket):
    job, name, _ = ticket
    token = governance.identity.set((name, "worker"))
    try:
        with write(db) as now:
            revision, checkpoint = check(db, ticket, now)
            p = handoff.guard(db, job, revision, checkpoint)
            handoff.resume(db, p, "approve")
            status = db.execute(
                "SELECT status FROM jobs WHERE id=?", (job,)
            ).fetchone()[0]
            if status not in ("done", "failed"):
                raise RuntimeError("Unexpected job state")
            db.execute(
                "UPDATE deliveries SET state=?,expires=NULL,finished=? WHERE job=?",
                (status, time.time(), job),
            )
            governance.log(db, "delivery_finish", job, worker=name, status=status)
            return status
    except Stale:
        raise
    except Exception as exc:
        # Roll back graph writes first. Never mark a successor's delivery blocked.
        reason = (
            str(exc)
            if isinstance(exc, tool_gateway.Denied)
            else "执行中断，请检查计划与服务日志"
        )
        with write(db) as now:
            check(db, ticket, now)
            db.execute(
                "UPDATE deliveries SET state='blocked',expires=NULL,reason=? WHERE job=?",
                (reason, job),
            )
            governance.log(db, "delivery_blocked", job, reason=reason)
        if not isinstance(exc, (ValueError, tool_gateway.Denied)):
            raise
        return "blocked"
    finally:
        governance.identity.reset(token)


def summary(db):
    now = time.time()
    workers = [
        {"name": name, "online": expires > now, "seen": seen}
        for name, seen, expires in db.execute("SELECT * FROM runners ORDER BY name")
    ]
    counts = dict(db.execute("SELECT state,count(*) FROM deliveries GROUP BY state"))
    units, ms = db.execute("""SELECT coalesce(sum(a.units),0),coalesce(sum(a.ms),0)
 FROM deliveries d JOIN attempts a ON d.job=a.job""").fetchone()
    done, elapsed = db.execute(
        """SELECT count(*),avg(finished-created) FROM deliveries WHERE state='done'"""
    ).fetchone()
    amount = Decimal(0)
    unpriced = 0
    for (payload,) in db.execute(
        "SELECT payload FROM context JOIN deliveries USING(job)"
    ):
        for entry in (json.loads(payload) or {}).get("usage", []):
            if entry.get("estimated_cny") is None:
                unpriced += 1
            else:
                amount += Decimal(str(entry["estimated_cny"]))
    return {
        "priced_model_cny": str(amount),
        "unpriced_entries": unpriced,
        "workers": workers,
        "states": counts,
        "worker_completed": done,
        "attempt_units": units,
        "attempt_ms": round(ms, 3),
        "mean_completed_seconds": round(elapsed, 3) if done else None,
        "expired": db.execute(
            "SELECT count(*) FROM deliveries WHERE state='running' AND expires<=?",
            (now,),
        ).fetchone()[0],
        "jobs": [
            r[0]
            for r in db.execute(
                "SELECT job FROM deliveries WHERE state IN ('blocked','running','waiting') ORDER BY priority DESC,created,job LIMIT 50"
            )
        ],
    }
