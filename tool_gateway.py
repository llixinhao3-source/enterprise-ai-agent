"""Authorize local tools against the approved plan and current departmental policy."""

import json
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

import governance
from business.actions import TOOLS

SCHEMA = """
CREATE TABLE IF NOT EXISTS tool_policy(name TEXT PRIMARY KEY,revision INTEGER,allowed TEXT,daily_limit INTEGER);
CREATE TABLE IF NOT EXISTS tool_usage(day TEXT,name TEXT,invocations INTEGER,PRIMARY KEY(day,name));
CREATE TABLE IF NOT EXISTS tool_receipt(job INTEGER,name TEXT,revision INTEGER,day TEXT,PRIMARY KEY(job,name));
"""


class Denied(ValueError):
    pass


@contextmanager
def transaction(db, job):
    try:
        with db:
            db.execute("BEGIN IMMEDIATE")
            yield
    except Denied as error:
        # The failed attempt and any final vote are already rolled back.
        with db:
            governance.log(db, "tool_denied", job, reason=str(error))
        raise


def today():
    return datetime.now(timezone(timedelta(hours=8))).date().isoformat()


def policy(db, name, day=None):
    if name not in TOOLS:
        raise ValueError("未知工具")
    day = day or today()
    row = db.execute(
        "SELECT revision,allowed,daily_limit FROM tool_policy WHERE name=?", (name,)
    ).fetchone()
    rev, allowed, cap = row or (0, None, None)
    used = db.execute(
        "SELECT invocations FROM tool_usage WHERE day=? AND name=?", (day, name)
    ).fetchone()
    return {
        "revision": rev,
        "allowed": json.loads(allowed) if allowed else None,
        "daily_limit": cap,
        "day": day,
        "used": used[0] if used else 0,
    }


def save(db, name, expected, allowed, daily_limit, eligible):
    if allowed is not None and (
        len(set(allowed)) != len(allowed) or not set(allowed) <= set(eligible)
    ):
        raise ValueError("仅可选用工具已注册的业务场景")
    if daily_limit is not None and (
        type(daily_limit) is not int or not 0 <= daily_limit <= 1_000_000
    ):
        raise ValueError("每日额度应为 0 至 1000000 的整数")
    with db:
        db.execute("BEGIN IMMEDIATE")
        if policy(db, name)["revision"] != expected:
            raise ValueError("工具策略已更新，请刷新")
        db.execute(
            "INSERT OR REPLACE INTO tool_policy VALUES(?,?,?,?)",
            (name, expected + 1, json.dumps(allowed), daily_limit),
        )
        governance.log(
            db,
            "tool_policy_changed",
            tool=name,
            revision=expected + 1,
            allowed=allowed,
            daily_limit=daily_limit,
        )
    return policy(db, name)


def authorize(db, job, text, names):
    member, role = governance.identity.get()
    if not db.in_transaction or role not in (
        "worker",
        "demo",
        "reviewer",
    ):
        raise Denied("需要审批身份和执行事务")
    approval = governance.snapshot(db, job)
    if role == "worker":
        if not db.execute(
            "SELECT 1 FROM deliveries WHERE job=? AND state='running' AND worker=?",
            (job, member),
        ).fetchone():
            raise Denied("无有效调度")
    else:
        governance.independent(approval)
    if approval["approved"] < approval["required"]:
        raise Denied("尚未完成会签")
    row = db.execute(
        "SELECT j.status,j.body,j.action,p.scenario,p.steps FROM jobs j LEFT JOIN plans p ON p.job=j.id WHERE j.id=?",
        (job,),
    ).fetchone()
    if (
        not row
        or row[0] not in (("queued",) if role == "worker" else ("pending", "failed"))
        or row[1] != text
    ):
        raise Denied("任务不可执行")
    _, _, action, scenario, steps = row
    approved = [k for k, _ in json.loads(steps)] if steps else [action]
    if names != approved or len(set(names)) != len(names):
        raise Denied("动作与审批计划不一致")
    day = today()
    for name in names:
        if (
            name not in TOOLS
            or db.execute("SELECT 1 FROM disabled WHERE name=?", (name,)).fetchone()
        ):
            raise Denied("工具未注册或已停用")
        rule = policy(db, name, day)
        if rule["allowed"] is not None and scenario not in rule["allowed"]:
            raise Denied(f"{name} 当前场景未获授权")
        if rule["daily_limit"] is not None and rule["used"] >= rule["daily_limit"]:
            raise Denied(f"{name} 今日额度已用完")
    pending = list(names)

    def invoke(name):
        if not db.in_transaction or not pending or pending.pop(0) != name:
            raise Denied("动作不在本次授权顺序内")
        rule = policy(db, name, day)
        db.execute(
            "INSERT INTO tool_receipt VALUES(?,?,?,?)",
            (job, name, rule["revision"], day),
        )
        db.execute(
            "INSERT INTO tool_usage VALUES(?,?,1) ON CONFLICT(day,name) DO UPDATE SET invocations=invocations+1",
            (day, name),
        )
        return TOOLS[name][1](db, text)

    return invoke
