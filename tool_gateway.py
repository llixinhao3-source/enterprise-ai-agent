"""Authorize local tools against the approved plan and current departmental policy."""

import json
import os
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

import governance
import sandbox
from business.actions import TOOLS

SCHEMA = """
CREATE TABLE IF NOT EXISTS isolated_jobs(job INTEGER PRIMARY KEY);
CREATE TABLE IF NOT EXISTS tool_controls(name TEXT PRIMARY KEY, submitters TEXT, reviewers TEXT, timeout_ms INTEGER);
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


def roster():
    import workspace

    people = json.loads(os.getenv("WORKFLOW_MEMBERS", "{}")).get(workspace.scope.get(), {})
    return {
        role: sorted(user for user, keys in people.items() if role in keys)
        for role in ("submitter", "reviewer")
    }


def controls(db, name):
    row = db.execute(
        "SELECT submitters,reviewers,timeout_ms FROM tool_controls WHERE name=?", (name,)
    ).fetchone()
    return {
        "submitters": json.loads(row[0]) if row else None,
        "reviewers": json.loads(row[1]) if row else None,
        "timeout_ms": row[2] if row else 5000,
    }


def save(db, name, expected, allowed, daily_limit, eligible, access=None):
    if access is not None:
        people = roster()
        for role, valid in people.items():
            selected = access[role + "s"]
            if selected is not None and (
                len(set(selected)) != len(selected) or not set(selected) <= set(valid)
            ):
                raise ValueError("请选择本部门对应岗位的成员")
        if not 1 <= access["timeout_ms"] <= 60000:
            raise ValueError("执行时限须在 1 到 60000 毫秒之间")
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
        if access is not None:
            db.execute(
                "INSERT OR REPLACE INTO tool_controls VALUES(?,?,?,?)",
                (name, json.dumps(access["submitters"]), json.dumps(access["reviewers"]), access["timeout_ms"]),
            )
        governance.log(
            db,
            "tool_policy_changed",
            controls=controls(db, name),
            tool=name,
            revision=expected + 1,
            allowed=allowed,
            daily_limit=daily_limit,
        )
    return policy(db, name)


def bind_executor(db, job):
    if sandbox.mode() == "docker":
        db.execute("INSERT OR IGNORE INTO isolated_jobs VALUES(?)", (job,))
    elif db.execute("SELECT 1 FROM isolated_jobs WHERE job=?", (job,)).fetchone():
        raise Denied("本任务要求 Docker 隔离执行")


def check_people(db, job):
    bind_executor(db, job)
    row = db.execute(
        "SELECT j.action,p.steps,c.owner FROM jobs j JOIN custody c ON c.job=j.id LEFT JOIN plans p ON p.job=j.id WHERE j.id=?",
        (job,),
    ).fetchone()
    if not row:
        raise Denied("缺少任务归属")
    action, steps, owner = row
    names = [k for k, _ in json.loads(steps)] if steps else [action]
    voters = {r[0] for r in db.execute("SELECT member FROM votes WHERE job=?", (job,))}
    member, role = governance.identity.get()
    if role != "worker":
        voters.add(member or "shared")
    for name in names:
        rule = controls(db, name)
        if rule["submitters"] is not None and owner not in rule["submitters"]:
            raise Denied(f"{name} 提交人未获授权")
        if rule["reviewers"] is not None and (
            not owner or not voters.issubset(rule["reviewers"])
        ):
            raise Denied(f"{name} 复核人未获授权")


class ToolTimeout(Denied):
    pass


def authorize(db, job, text, names, runs=None):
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
    check_people(db, job)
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
        limit = controls(db, name)["timeout_ms"]
        if sandbox.mode() == "docker":
            return sandbox.execute(db, name, text, limit, runs if runs is not None else [])
        started = time.monotonic_ns()
        result = TOOLS[name][1](db, text)
        # Local trusted plugins share the transaction. Never commit a late result.
        if time.monotonic_ns() - started >= limit * 1_000_000:
            raise ToolTimeout(f"{name} 执行超时")
        return result

    return invoke


def dashboard(db, eligible, scenarios):
    day = today()
    disabled = {r[0] for r in db.execute("SELECT name FROM disabled")}
    tools = {}
    for name, (description, _) in TOOLS.items():
        tools[name] = {
            **policy(db, name, day),
            **controls(db, name),
            "description": description,
            "enabled": name not in disabled,
            "scenes": {
                k: {"title": scenarios[k]["title"],
                    "required": governance.POLICY["scenarios"].get(k, governance.POLICY["default"])}
                for k in eligible(name)
            },
        }
    recent = db.execute(
        """SELECT a.seq,a.at,a.job,a.action,a.detail,c.owner,a.member
        FROM audit a LEFT JOIN custody c ON c.job=a.job
        WHERE a.action IN ('executed','tool_denied','delivery_blocked','tool_policy_changed')
        ORDER BY a.seq DESC LIMIT 50"""
    )
    return {
        "executor": sandbox.mode(),
        "roles": roster(),
        "tools": tools,
        "recent": [
            dict(seq=i, at=at, job=j, action=k, owner=o, actor=m, detail=json.loads(d))
            for i, at, j, k, d, o, m in recent
        ],
    }
