"""Ordered, department-scoped proposal batches. One item per worker turn."""

import json
import os
import time
import uuid

import governance
import workspace

DDL = """CREATE TABLE IF NOT EXISTS batches(
 id TEXT PRIMARY KEY, space TEXT NOT NULL, client_key TEXT NOT NULL,
 payload TEXT NOT NULL, state TEXT NOT NULL, total INTEGER NOT NULL,
 jobs TEXT NOT NULL, due DOUBLE PRECISION NOT NULL, created DOUBLE PRECISION NOT NULL,
 tries INTEGER NOT NULL DEFAULT 0, generation INTEGER NOT NULL DEFAULT 0,
 UNIQUE(space, client_key))"""

HISTORY = """CREATE TABLE IF NOT EXISTS batch_controls(
 batch TEXT, seq INTEGER, member TEXT, action TEXT, state TEXT,
 created DOUBLE PRECISION, PRIMARY KEY(batch,seq))"""


def remember(sql, key, action, state):
    # Called while holding the batch row or during the creating transaction.
    sql(
        """INSERT INTO batch_controls
        SELECT ?,coalesce(max(seq),0)+1,?,?,?,? FROM batch_controls WHERE batch=?""",
        (key, governance.owner() or "shared", action, state, time.time(), key),
    )


CHANGES = {
    "pause": {"queued": "paused", "running": "pausing"},
    "cancel": {
        "queued": "cancelled",
        "paused": "cancelled",
        "running": "cancelling",
        "pausing": "cancelling",
        "failed": "cancelled",
        "budget_blocked": "cancelled",
    },
    "resume": {"paused": "queued", "failed": "queued", "budget_blocked": "queued"},
}


def lock():
    return " FOR UPDATE" if os.getenv("QUEUE_DSN") else ""


def create(sql, entries, client_key):
    client_key = governance.scoped_key(client_key)
    key = uuid.uuid4().hex
    space = workspace.scope.get()
    payload = json.dumps(entries, sort_keys=True)
    now = time.time()
    inserted = sql(
        """INSERT INTO batches(id,space,client_key,payload,state,total,jobs,due,created)
        VALUES(?,?,?,?,'queued',?,'[]',?,?) ON CONFLICT(space,client_key) DO NOTHING""",
        (key, space, client_key, payload, len(entries), now, now),
    ).rowcount
    key, original = sql(
        "SELECT id,payload FROM batches WHERE space=? AND client_key=?",
        (space, client_key),
    ).fetchone()
    if payload != original:
        raise ValueError("批次提交编号已用于其他内容")
    if inserted:
        governance.attach(sql, key)
        remember(sql, key, "create", "queued")
    return status(sql, key)


def recent(sql):
    return [
        {"id": key, "state": state, "total": total}
        for key, state, total in sql(
            "SELECT id,state,total FROM batches WHERE space=? "
            "AND (?='' OR id IN (SELECT request FROM ownership WHERE member=?)) ORDER BY created DESC LIMIT 20",
            (workspace.scope.get(), governance.private(), governance.private()),
        )
    ]


def status(sql, key):
    governance.check_queue(sql, key)
    row = sql(
        "SELECT state,total,jobs,tries FROM batches WHERE id=? AND space=?",
        (key, workspace.scope.get()),
    ).fetchone()
    if not row:
        raise ValueError("找不到批次")
    state, total, history, tries = row
    jobs = json.loads(history)
    return {
        "id": key,
        "state": state,
        "total": total,
        "completed": len(jobs),
        "jobs": jobs,
        "tries": tries,
        "controls": [
            {"seq": seq, "member": member, "action": action, "state": after, "at": at}
            for seq, member, action, after, at in sql(
                "SELECT seq,member,action,state,created FROM batch_controls WHERE batch=? ORDER BY seq DESC LIMIT 100",
                (key,),
            )
        ],
        "actions": [a for a, table in CHANGES.items() if state in table],
    }


def control(sql, key, action):
    governance.check_queue(sql, key)
    row = sql(
        "SELECT state FROM batches WHERE id=? AND space=?" + lock(),
        (key, workspace.scope.get()),
    ).fetchone()
    if not row or row[0] not in CHANGES.get(action, {}):
        raise ValueError("批次不存在或状态已变化，请刷新")
    state = CHANGES[action][row[0]]
    if action == "resume":
        sql(
            "UPDATE batches SET state=?,tries=0,due=? WHERE id=?",
            (state, time.time(), key),
        )
    else:
        sql("UPDATE batches SET state=? WHERE id=?", (state, key))
    remember(sql, key, action, state)
    return status(sql, key)


def claim(sql):
    now = time.time()
    row = sql(
        """SELECT id,space,payload,jobs,tries,generation,state FROM batches
        WHERE state IN ('queued','running','pausing','cancelling') AND due<=?
        ORDER BY due,created LIMIT 1"""
        + (" FOR UPDATE SKIP LOCKED" if lock() else ""),
        (now,),
    ).fetchone()
    if not row:
        return None
    key, space, payload, history, attempt, generation, state = row
    index = len(json.loads(history))
    stopping = state in ("pausing", "cancelling")
    sql(
        """UPDATE batches SET state=?,generation=generation+1,tries=tries+1,due=? WHERE id=?""",
        (state if stopping else "running", now + 360, key),
    )
    # After a stop request, recover an expired worker's receipt only.
    item = (
        f"{key}:{index + 1}",
        space,
        json.dumps(json.loads(payload)[index]),
        3 if stopping else attempt,
    )
    return key, generation + 1, item


def finish(sql, key, generation, result, job, retry_at):
    row = sql(
        "SELECT state,jobs,total FROM batches WHERE id=? AND generation=?" + lock(),
        (key, generation),
    ).fetchone()
    if not row or row[0] not in ("running", "pausing", "cancelling"):
        return
    state, history, total = row
    jobs = json.loads(history)
    if job:
        jobs.append(job)
    if len(jobs) == total:
        target = "completed"
    elif state in ("pausing", "cancelling"):
        target = "paused" if state == "pausing" else "cancelled"
    else:
        target = "queued" if job else result
    sql(
        """UPDATE batches SET state=?,jobs=?,due=?,tries=CASE WHEN ?=1 THEN 0 ELSE tries END
        WHERE id=? AND generation=?""",
        (
            target,
            json.dumps(jobs),
            retry_at or time.time(),
            int(bool(job)),
            key,
            generation,
        ),
    )
