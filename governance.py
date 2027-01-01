"""Named-member ownership, approval snapshots and transactional event history."""

import json
from contextvars import ContextVar
from pathlib import Path

identity = ContextVar("member_role", default=("", "demo"))
POLICY = json.loads((Path(__file__).parent / "business/approvals.json").read_text())
if any(
    type(n) is not int or not 1 <= n <= 10
    for n in [POLICY["default"], *POLICY["scenarios"].values()]
):
    raise ValueError("审批人数必须在 1 到 10 之间")

SCHEMA = """
CREATE TABLE IF NOT EXISTS custody(job INTEGER PRIMARY KEY, owner TEXT, required INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS votes(job INTEGER, member TEXT, PRIMARY KEY(job,member));
CREATE TABLE IF NOT EXISTS audit(
 seq INTEGER PRIMARY KEY, at TEXT DEFAULT CURRENT_TIMESTAMP,
 member TEXT NOT NULL, role TEXT NOT NULL, action TEXT NOT NULL,
 job INTEGER, detail TEXT NOT NULL);
CREATE INDEX IF NOT EXISTS audit_job ON audit(job,seq);
"""
QUEUE_SCHEMA = """CREATE TABLE IF NOT EXISTS ownership(
 request TEXT PRIMARY KEY, member TEXT NOT NULL)"""


def owner():
    return identity.get()[0]


def private():
    member, role = identity.get()
    return member if role == "submitter" else ""


def scoped_key(key):
    return f"{owner()}/{key}" if owner() and key else key


def attach(sql, key):
    if owner():
        sql(
            "INSERT INTO ownership VALUES(?,?) ON CONFLICT(request) DO NOTHING",
            (key, owner()),
        )


def queue_member(sql, key):
    row = sql(
        "SELECT member FROM ownership WHERE request=?", (key.split(":")[0],)
    ).fetchone()
    return row[0] if row else ""


def check_queue(sql, key):
    if private() and queue_member(sql, key) != private():
        raise ValueError("找不到记录")


def log(db, action, job=None, **detail):
    member, role = identity.get()
    db.execute(
        "INSERT INTO audit(member,role,action,job,detail) VALUES(?,?,?,?,?)",
        (member or "shared", role, action, job, json.dumps(detail, ensure_ascii=False)),
    )


def events(db, job=None, before=None):
    rows = db.execute(
        """SELECT seq,at,member,role,action,job,detail FROM audit
        WHERE (? IS NULL OR job=?) AND (? IS NULL OR seq<?) ORDER BY seq DESC LIMIT 100""",
        (job, job, before, before),
    )
    return [
        {
            "seq": n,
            "utc": at,
            "member": member,
            "role": role,
            "action": action,
            "job": j,
            "detail": json.loads(detail),
        }
        for n, at, member, role, action, j, detail in rows
    ]


def register(db, job, scenario, status, request_id, required=None):
    need = POLICY["scenarios"].get(scenario, POLICY["default"]) if owner() else 1
    if required is not None:
        if not owner():
            raise ValueError("交付版本仅允许具名成员提交")
        need = max(need, required)
    db.execute("INSERT INTO custody VALUES(?,?,?)", (job, owner(), need))
    log(
        db,
        "submitted",
        job,
        request_id=request_id,
        scenario=scenario,
        required=need,
        status=status,
    )


def snapshot(db, job):
    row = db.execute(
        "SELECT owner,required FROM custody WHERE job=?", (job,)
    ).fetchone()
    member, need = row or ("", 1)
    if private() and private() != member:
        raise ValueError("找不到任务")
    voters = [
        r[0]
        for r in db.execute(
            "SELECT member FROM votes WHERE job=? ORDER BY rowid", (job,)
        )
    ]
    return {
        "owner": member,
        "required": need,
        "approved": len(voters),
        "self": bool(member and member == owner()),
        "voted": bool(owner() and owner() in voters),
        "compatible": bool(member) == bool(owner()),
    }


def independent(info):
    if not info["compatible"]:
        raise ValueError("身份模式已变化，请使用原模式处理存量任务")
    if info["self"]:
        raise ValueError("提交人不能审批或重试自己的任务")


def vote(db, job, approved):
    info = snapshot(db, job)
    independent(info)
    if info["voted"]:
        raise ValueError("同一成员不能重复表决")
    if not approved:
        log(db, "rejected", job)
        return True
    db.execute("INSERT INTO votes VALUES(?,?)", (job, owner() or "shared"))
    n = info["approved"] + 1
    log(db, "approved", job, count=n, required=info["required"])
    return n >= info["required"]
