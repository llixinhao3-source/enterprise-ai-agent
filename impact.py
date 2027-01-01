"""Management snapshots. Only anonymous aggregates leave a department."""

import json
import os
import sqlite3
from contextlib import closing
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

import governance
import operations
import workspace


def delivery_mix(db, period):
    """Disjoint outcomes for connector jobs, grouped by original submission month."""
    row = db.execute(
        """WITH cohort AS (
        SELECT o.job, o.state,
          EXISTS(SELECT 1 FROM audit a WHERE a.job=o.job AND (
           a.action IN ('dispatch_resumed','dispatch_promoted') OR (a.action='dispatch_added' AND a.role='admin')
           OR (a.action='connector_attempt' AND a.role!='worker'))) AS human,
          EXISTS(SELECT 1 FROM audit a WHERE a.job=o.job AND a.role='worker'
           AND a.action='connector_attempt' AND json_extract(a.detail,'$.state')='done') AS worker_done
        FROM connector_outbox o JOIN jobs j ON j.id=o.job
        WHERE strftime('%Y-%m',j.created,'+8 hours')=?)
        SELECT count(*),count(*) FILTER(WHERE worker_done AND NOT human AND state='done'),
        count(*) FILTER(WHERE human),count(*) FILTER(WHERE human AND state='done')
        FROM cohort""",
        (period,),
    ).fetchone()
    return dict(zip(("total", "automatic", "human", "human_done"), row, strict=True))


def attribute(groups, raw, status, resolved):
    # Multi-model tasks cannot assign a single outcome to a particular model.
    calls = [r for r in json.loads(raw or "[]") if r.get("kind") == "generation"]
    names = {r.get("model") for r in calls}
    if len(names) != 1 or not all(names):
        return int(bool(calls))
    name = next(iter(names))
    group = groups.setdefault(
        name,
        {
            "model": name,
            "jobs": 0,
            "done": 0,
            "feedback": 0,
            "resolved": 0,
            "unknown": 0,
            "cost": Decimal(0),
        },
    )
    group["jobs"] += 1
    if status == "done":
        group["done"] += 1
        group["feedback"] += resolved is not None
        group["resolved"] += resolved == 1
    group["unknown"] += any(r.get("estimated_cny") is None for r in calls)
    group["cost"] += sum(
        Decimal(str(r["estimated_cny"]))
        for r in calls
        if r.get("estimated_cny") is not None
    )
    return 0


def snapshot(db, period, eligible, *, own=True):
    rows = db.execute(
        """
    SELECT j.status,u.owner,json_extract(c.payload,'$.routing.path'),t.manual,t.assisted,f.resolved,
           json_extract(c.payload,'$.usage')
    FROM jobs j LEFT JOIN custody u ON u.job=j.id
    LEFT JOIN context c ON c.job=j.id
    LEFT JOIN employee_feedback f ON f.job=j.id AND f.revision=(
       SELECT max(revision) FROM employee_feedback WHERE job=j.id)
    LEFT JOIN paired_time t ON t.job=f.job AND t.revision=f.revision
    WHERE strftime('%Y-%m',j.created,'+8 hours')=?""",
        (period,),
    )
    active = set()
    total = done = manual = asked = pairs = before = after = unresolved = 0
    confirmed = {"pairs": 0, "before": 0, "after": 0}
    models = {}
    excluded = 0
    for status, owner, path, minutes, assisted, resolved, raw in rows:
        if own:
            excluded += attribute(models, raw, status, resolved)
        total += 1
        if owner in eligible:
            active.add(owner)
        manual += path == "manual"
        asked += path == "ask"
        if status == "done":
            done += 1
            unresolved += resolved == 0
            if minutes is not None and assisted is not None:
                pairs += 1
                before += minutes
                after += assisted
                if resolved == 1:
                    confirmed["pairs"] += 1
                    confirmed["before"] += minutes
                    confirmed["after"] += assisted
    usage = operations.usage(db, period)
    return {
        "confirmed": confirmed,
        "delivery": delivery_mix(db, period),
        "models": [
            {**m, "cost": format(m["cost"], "f")} for _, m in sorted(models.items())
        ]
        if own
        else None,
        "excluded": excluded if own else None,
        "period": period,
        "total": total,
        "done": done,
        "manual": manual,
        "asked": asked,
        "eligible": len(eligible),
        "active": len(active),
        "pairs": pairs,
        "before": before,
        "after": after,
        "unresolved": unresolved,
        "known": usage["known_cny"],
        "unknown": usage["unknown"],
        "calls": usage["calls"],
    }


def report(db, period):
    previous = (date.fromisoformat(period + "-01") - timedelta(days=1)).isoformat()[:7]
    origin = workspace.scope.get()
    member, role = governance.identity.get()
    roster = json.loads(os.getenv("WORKFLOW_MEMBERS", "{}"))
    targets = []
    if member and origin and role == "admin":
        try:
            targets = (
                json.loads(os.getenv("VALUE_COMPARISONS") or "{}")
                .get(origin, {})
                .get(member, [])
            )
        except (ValueError, AttributeError) as exc:
            raise ValueError("部门成效授权配置无效") from exc
        if not isinstance(targets, list) or not all(
            isinstance(t, str) for t in targets
        ):
            raise ValueError("部门成效授权配置无效")

    def pair(conn, department):
        eligible = {
            name
            for name, roles in roster.get(department, {}).items()
            if "submitter" in roles
        }
        return {
            "department": department or "demo",
            "months": [
                snapshot(conn, p, eligible, own=department == origin)
                for p in (previous, period)
            ],
        }

    result = [pair(db, origin)]
    for target in sorted(set(targets) - {origin}):
        if target not in roster or target.split(".")[0] != origin.split(".")[0]:
            continue
        token = workspace.scope.set(target)
        try:
            uri = Path(workspace.path()).absolute().as_uri() + "?mode=ro"
        finally:
            workspace.scope.reset(token)
        try:
            with closing(sqlite3.connect(uri, uri=True, timeout=1)) as peer:
                peer.execute("BEGIN")
                result.append(pair(peer, target))
        except sqlite3.Error:
            result.append({"department": target, "unavailable": True})
    return {"period": period, "departments": result}
