"""Durable proposal queue. Workers never approve business writes."""

import json, os, sqlite3, time, uuid
from contextlib import contextmanager
from pathlib import Path
import service, workspace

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
    with transaction() as sql:
        sql(DDL)


def enqueue(data):
    key = uuid.uuid4().hex
    with transaction() as sql:
        sql(
            "INSERT INTO proposal_queue(id,space,payload,state,created) VALUES(?,?,?,'queued',?)",
            (key, workspace.scope.get(), json.dumps(data), time.time()),
        )
    return dict(id=key, state="queued")


def status(key):
    with transaction() as sql:
        row = sql(
            "SELECT state,tries,job FROM proposal_queue WHERE id=? AND space=?",
            (key, workspace.scope.get()),
        ).fetchone()
    if not row:
        raise ValueError("找不到队列任务")
    return dict(id=key, state=row[0], tries=row[1], job=row[2])


def claim():
    now = time.time()
    lock = " FOR UPDATE SKIP LOCKED" if os.getenv("QUEUE_DSN") else ""
    with transaction() as sql:
        row = sql(
            "SELECT id,space,payload,tries FROM proposal_queue WHERE state='queued' OR (state='running' AND lease<?) ORDER BY created LIMIT 1"
            + lock,
            (now,),
        ).fetchone()
        if row:
            sql(
                "UPDATE proposal_queue SET state='running',lease=?,tries=tries+1 WHERE id=?",
                (now + 360, row[0]),
            )
        return row


def once():
    row = claim()
    if not row:
        return False
    key, name, payload, attempt = row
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
    except ValueError:
        state = "failed"
    except Exception:
        state = "queued" if attempt < 2 else "failed"
    finally:
        workspace.scope.reset(token)
    with transaction() as sql:
        sql(
            "UPDATE proposal_queue SET state=?,job=?,lease=NULL WHERE id=? AND tries=?",
            (state, job, key, attempt + 1),
        )
    return True


if __name__ == "__main__":
    init()
    while True:
        if not once():
            time.sleep(0.5)
