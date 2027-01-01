"""Durable proposal queue. Workers never approve business writes."""

import json
import logging
import os
import sqlite3
import time
import uuid
from contextlib import closing, contextmanager
from pathlib import Path

import batches
import budget
import governance
import service
import workspace

DDL = """CREATE TABLE IF NOT EXISTS proposal_queue(
 id TEXT PRIMARY KEY, space TEXT NOT NULL, payload TEXT NOT NULL, state TEXT NOT NULL,
 created DOUBLE PRECISION NOT NULL, lease DOUBLE PRECISION, tries INTEGER DEFAULT 0, job INTEGER)"""


@contextmanager
def transaction():
    dsn = os.getenv("QUEUE_DSN")
    if dsn:
        import psycopg

        conn = psycopg.connect(dsn)
    else:
        base = Path(os.getenv("TASK_DB", "tasks.db"))
        conn = sqlite3.connect(str(base) + ".queue.db", timeout=15)
    try:
        with conn:
            if not dsn:
                conn.execute("BEGIN IMMEDIATE")

            def sql(q, args=()):
                return conn.execute(q.replace("?", "%s") if dsn else q, args)

            yield sql
    finally:
        conn.close()


def init():
    # Read-only quick path. Do not take a second writer lock on every API call.
    if not os.getenv("QUEUE_DSN"):
        path = os.getenv("TASK_DB", "tasks.db") + ".queue.db"
        with closing(sqlite3.connect(path, timeout=15)) as connection:
            names = {
                r[0]
                for r in connection.execute(
                    "SELECT name FROM sqlite_master WHERE type IN ('table','index')"
                )
            }
        if {
            "proposal_queue",
            "proposal_open_by_age",
            "proposal_keys",
            "batches",
            "batch_controls",
            "ownership",
        } <= names:
            return
    with transaction() as sql:
        if os.getenv("QUEUE_DSN"):
            # Serialize first-use DDL when several API processes start together.
            sql("SELECT pg_advisory_xact_lock(561202)")
        sql(DDL)
        sql("""CREATE INDEX IF NOT EXISTS proposal_open_by_age
               ON proposal_queue(created, id) WHERE state IN ('queued','running')""")
        sql(batches.DDL)
        sql(batches.HISTORY)
        sql(governance.QUEUE_SCHEMA)
        sql("""CREATE TABLE IF NOT EXISTS proposal_keys(
            space TEXT NOT NULL, client_key TEXT NOT NULL, request TEXT NOT NULL,
            PRIMARY KEY(space,client_key))""")


def enqueue(data, client_key=None):
    key = uuid.uuid4().hex
    space = workspace.scope.get()
    client_key = governance.scoped_key(client_key)
    payload = json.dumps(data, sort_keys=True)
    with transaction() as sql:
        if client_key is not None:
            # Reserve and enqueue atomically. A competing insert waits for commit.
            inserted = sql(
                "INSERT INTO proposal_keys(space,client_key,request) VALUES(?,?,?) "
                "ON CONFLICT(space,client_key) DO NOTHING",
                (space, client_key, key),
            ).rowcount
            if not inserted:
                row = sql(
                    "SELECT q.id,q.payload,q.state FROM proposal_keys k "
                    "JOIN proposal_queue q ON q.id=k.request AND q.space=k.space "
                    "WHERE k.space=? AND k.client_key=?",
                    (space, client_key),
                ).fetchone()
                if not row or row[1] != payload:
                    raise ValueError("提交编号已占用，请核对原请求或使用新编号")
                return {"id": row[0], "state": row[2]}
        sql(
            "INSERT INTO proposal_queue(id,space,payload,state,created) VALUES(?,?,?,'queued',?)",
            (key, space, payload, time.time()),
        )
        governance.attach(sql, key)
    return {"id": key, "state": "queued"}


def status(key):
    with transaction() as sql:
        governance.check_queue(sql, key)
        row = sql(
            "SELECT state,tries,job,lease FROM proposal_queue WHERE id=? AND space=?",
            (key, workspace.scope.get()),
        ).fetchone()
    if not row:
        raise ValueError("找不到队列任务")
    result = {"id": key, "state": row[0], "tries": row[1], "job": row[2]}
    if row[0] == "queued" and row[3] is not None:
        result["retry_at"] = row[3]
    return result


def claim():
    now = time.time()
    lock = " FOR UPDATE SKIP LOCKED" if os.getenv("QUEUE_DSN") else ""
    with transaction() as sql:
        row = sql(
            "SELECT id,space,payload,tries FROM proposal_queue "
            "WHERE state IN ('queued','running') AND (lease IS NULL OR lease<=?) "
            "ORDER BY created,id LIMIT 1" + lock,
            (now,),
        ).fetchone()
        if row:
            sql(
                "UPDATE proposal_queue SET state='running',lease=?,tries=tries+1 WHERE id=?",
                (now + 360, row[0]),
            )
        return row


def process(row):
    key, name, payload, attempt = row
    with transaction() as sql:
        member = governance.queue_member(sql, key)
    origin = governance.identity.set((member, "submitter"))
    token = workspace.scope.set(name)
    job = None
    try:
        with service.database() as db:
            receipt = db.execute(
                "SELECT job FROM receipts WHERE request=?", (key,)
            ).fetchone()
        if receipt:
            job = receipt[0]
        elif attempt < 3:
            job = service.propose(**json.loads(payload), request_id=key)
        state = "ready" if job else "failed"
    except budget.BudgetExceeded:
        state = "budget_blocked"
    except service.WorkerUnavailable:
        state = "queued" if attempt < 2 else "failed"
    except ValueError:
        state = "failed"
    except Exception as exc:  # noqa: BLE001 -- isolate failed jobs from the worker loop
        logging.getLogger(__name__).error(
            "Queue attempt %d failed (%s)", attempt + 1, type(exc).__name__
        )
        state = "queued" if attempt < 2 else "failed"
    finally:
        governance.identity.reset(origin)
        workspace.scope.reset(token)
    retry_at = time.time() + (2, 8)[attempt] if state == "queued" else None
    return state, job, retry_at


def batch_once():
    with transaction() as sql:
        batch = batches.claim(sql)
    if not batch:
        return False
    key, generation, item = batch
    outcome = process(item)
    with transaction() as sql:
        batches.finish(sql, key, generation, *outcome)
    return True


def finish(row, outcome):
    """Only the active claimant can complete a running proposal, once."""
    key, _, _, attempt = row
    state, job, retry_at = outcome
    with transaction() as sql:
        return (
            sql(
                """UPDATE proposal_queue SET state=?,job=?,lease=?
               WHERE id=? AND tries=? AND state='running'""",
                (state, job, retry_at, key, attempt + 1),
            ).rowcount
            == 1
        )


def once():
    row = claim()
    if not row:
        return False
    finish(row, process(row))
    return True


if __name__ == "__main__":
    init()
    while True:
        single = once()
        if not batch_once() and not single:
            time.sleep(0.5)
