"""Durable state for connector dispatch. Callers own the department scope."""

import time

from redis.exceptions import RedisError

import governance

SCHEMA = """
CREATE TABLE IF NOT EXISTS connector_auto(name TEXT PRIMARY KEY,enabled INTEGER,version INTEGER);
CREATE TABLE IF NOT EXISTS connector_tasks(
 job INTEGER PRIMARY KEY,phase TEXT,priority INTEGER,due INTEGER,version INTEGER DEFAULT 1,
 base INTEGER DEFAULT 0,losses INTEGER DEFAULT 0);
CREATE INDEX IF NOT EXISTS connector_due ON connector_tasks(phase,due);
CREATE TABLE IF NOT EXISTS connector_heartbeat(id INTEGER PRIMARY KEY,seen INTEGER,transport TEXT);
"""
LEASE = 30


def now():
    return int(time.time())


def info(db, job):
    row = db.execute(
        "SELECT phase,priority,due,version,base,losses FROM connector_tasks WHERE job=?",
        (job,),
    ).fetchone()
    return (
        dict(zip(("phase", "priority", "due", "version", "base", "losses"), row))
        if row
        else None
    )


def snapshot(db):
    beat = db.execute(
        "SELECT seen,transport FROM connector_heartbeat WHERE id=1"
    ).fetchone()
    return {
        "auto": {
            n: {"enabled": bool(e), "version": v}
            for n, e, v in db.execute("SELECT * FROM connector_auto")
        },
        "counts": dict(
            db.execute("SELECT phase,count(*) FROM connector_tasks GROUP BY phase")
        ),
        "online": bool(beat and now() - beat[0] < 45),
        "transport": beat[1] if beat else None,
    }


def add(db, job, priority=0):
    db.execute(
        "INSERT INTO connector_tasks(job,phase,priority,due) VALUES(?,'waiting',?,?)",
        (job, priority, now()),
    )
    governance.log(db, "dispatch_added", job, priority=priority)


def enqueue(db, job, name):
    if db.execute(
        "SELECT 1 FROM connector_auto WHERE name=? AND enabled=1", (name,)
    ).fetchone():
        add(db, job)


def command(db, action, version, name="", job=None):
    with db:
        db.execute("BEGIN IMMEDIATE")
        if action in ("enable", "disable"):
            current = snapshot(db)["auto"].get(name, {})
            if (
                current.get("version", 0) != version
                or not db.execute(
                    "SELECT 1 FROM connector_registry WHERE name=? AND (enabled=1 OR ?='disable')",
                    (name, action),
                ).fetchone()
            ):
                raise ValueError("请启用连接器并刷新设置")
            db.execute(
                "INSERT OR REPLACE INTO connector_auto VALUES(?,?,?)",
                (name, action == "enable", version + 1),
            )
            governance.log(
                db, "dispatch_setting", None, name=name, enabled=action == "enable"
            )
        else:
            row = db.execute(
                "SELECT state,attempts FROM connector_outbox JOIN connector_registry USING(name) WHERE job=? AND enabled=1",
                (job,),
            ).fetchone()
            task = info(db, job)
            if not row or version != (task or {}).get("version", 0):
                raise ValueError("请启用连接器并刷新任务")
            if (
                not task
                and action in ("queue", "urgent")
                and row[0] in ("ready", "retry")
            ):
                add(db, job, int(action == "urgent"))
            elif task and action == "urgent" and task["phase"] == "waiting":
                db.execute(
                    "UPDATE connector_tasks SET priority=1,version=version+1 WHERE job=?",
                    (job,),
                )
                governance.log(db, "dispatch_promoted", job)
            elif task and action == "requeue" and task["phase"] in ("dead", "paused"):
                db.execute(
                    "UPDATE connector_tasks SET phase='waiting',due=?,base=?,losses=0,version=version+1 WHERE job=?",
                    (now(), row[1], job),
                )
                db.execute(
                    "UPDATE connector_outbox SET state='retry' WHERE job=?", (job,)
                )
                governance.log(db, "dispatch_resumed", job, previous=row[1])
            else:
                raise ValueError("任务状态已变化，请刷新")
        return snapshot(db)


def guard(task, lease):
    if task is None and lease is None:
        return 0
    if (
        task
        and lease == task["version"]
        and task["phase"] == "running"
        and task["due"] > now()
    ):
        return task["base"]
    raise ValueError("任务已交由调度器处理或领取已过期")


def finish(db, job, state, n):
    phase = {"failed": "dead", "retry": "waiting"}.get(state, state)
    delay = 2**n if state == "retry" else 0
    db.execute(
        "UPDATE connector_tasks SET phase=?,due=?,version=version+1 WHERE job=?",
        (phase, now() + delay, job),
    )
    governance.log(db, "dispatch_result", job, phase=phase, delay=delay)


READY = """SELECT job,priority,due FROM connector_tasks WHERE phase='waiting' AND due<=?
 ORDER BY priority DESC,due,job LIMIT 100"""


def claim(db, broker, key):
    stamp = now()
    rows = db.execute(READY, (stamp,)).fetchall()
    hint = None
    transport = "redis"
    try:
        if rows:
            broker.zadd(key, {str(j).zfill(20): d - p * 10**11 for j, p, d in rows})
            popped = broker.zpopmin(key)
            if popped:
                hint = int(popped[0][0])
        else:
            broker.ping()
    except (RedisError, ConnectionError, TimeoutError, ValueError, OverflowError):
        transport = "sqlite"
    with db:
        db.execute("BEGIN IMMEDIATE")
        stamp = now()
        db.execute(
            "INSERT OR REPLACE INTO connector_heartbeat VALUES(1,?,?)",
            (stamp, transport),
        )
        for job, losses in db.execute(
            "SELECT job,losses FROM connector_tasks WHERE phase='running' AND due<=?",
            (stamp,),
        ).fetchall():
            phase = "dead" if losses >= 2 else "waiting"
            db.execute(
                "UPDATE connector_tasks SET phase=?,losses=losses+1,version=version+1 WHERE job=?",
                (phase, job),
            )
            governance.log(db, "dispatch_expired", job, phase=phase)
        # Accept a Redis candidate only if still eligible and no urgent job
        # has overtaken it. Lost, duplicate and expired hints use SQL recovery.
        candidate = None
        if hint is not None and 0 < hint < 2**63:
            candidate = db.execute(
                """SELECT job FROM connector_tasks t
                   WHERE job=? AND phase='waiting' AND due<=?
                   AND NOT EXISTS (SELECT 1 FROM connector_tasks
                     WHERE phase='waiting' AND priority>t.priority AND due<=?)""",
                (hint, stamp, stamp),
            ).fetchone()
        candidate = candidate or db.execute(READY, (stamp,)).fetchone()
        if not candidate:
            return None
        job = candidate[0]
        db.execute(
            "UPDATE connector_tasks SET phase='running',due=?,version=version+1 WHERE job=?",
            (stamp + LEASE, job),
        )
        version = info(db, job)["version"]
        governance.log(db, "dispatch_claim", job, version=version, transport=transport)
        return (
            job,
            db.execute(
                "SELECT attempts FROM connector_outbox WHERE job=?", (job,)
            ).fetchone()[0],
            version,
        )
