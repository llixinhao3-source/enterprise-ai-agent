"""Management snapshots. Only anonymous aggregates leave a department."""

import json
import os
import sqlite3
from contextlib import closing
from datetime import date, timedelta
from pathlib import Path

import governance
import operations
import workspace


def snapshot(db, period, eligible):
    rows = db.execute(
        """
    SELECT j.status,u.owner,json_extract(c.payload,'$.routing.path'),t.manual,t.assisted,f.resolved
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
    for status, owner, path, minutes, assisted, resolved in rows:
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
    usage = operations.usage(db, period)
    return {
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
                json.loads(os.getenv("VALUE_COMPARISONS", "{}"))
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
            "months": [snapshot(conn, p, eligible) for p in (previous, period)],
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
