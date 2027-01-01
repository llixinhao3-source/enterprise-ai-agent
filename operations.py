"""Monthly department aggregates. Never return request text or employee identities."""

import json
import os
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from decimal import Decimal
from pathlib import Path

import diagnosis
import governance
import resource_center
import workspace


def latency(samples):
    samples.sort()
    return {
        "samples": len(samples),
        "p95_ms": samples[(95 * len(samples) - 1) // 100] if samples else None,
    }


def usage(db, period, details=False):
    calls = denied = failed = tokens = incomplete = 0
    amount = Decimal(0)
    stages = defaultdict(list)
    for stage, status, raw in db.execute(
        "SELECT stage,status,usage FROM resource_calls WHERE period=?", (period,)
    ):
        if status in ("denied", "skipped"):
            denied += status == "denied"
            continue
        calls += 1
        failed += status == "failed"
        record = json.loads(raw)
        rows = record.get("rows", [])
        unknown = not rows
        for row in rows:
            tokens += (row.get("input") or 0) + (row.get("output") or 0)
            if row.get("estimated_cny") is None:
                unknown = True
            else:
                amount += Decimal(row["estimated_cny"])
        incomplete += unknown
        if details and status == "done" and record.get("elapsed_ms") is not None:
            stages[stage].append(record["elapsed_ms"])
    summary = dict(calls=calls, denied=denied, failed=failed, tokens=tokens,
                   unknown=incomplete, known_cny=format(amount, "f"))
    if details:
        summary["latency"] = [
            dict(name=resource_center.STAGES.get(stage, stage), **latency(times))
            for stage, times in sorted(stages.items())
        ]
    return summary


def peers(period):
    origin = workspace.scope.get()
    member, role = governance.identity.get()
    if role != "admin" or not origin or not member:
        return []
    grants = json.loads(os.getenv("OPS_COMPARISONS") or "{}")
    if not isinstance(grants, dict) or not isinstance(grants.get(origin, {}), dict):
        raise ValueError("部门对比配置无效")
    roster = json.loads(os.getenv("WORKFLOW_MEMBERS", "{}"))
    targets = grants.get(origin, {}).get(member, [])
    if not isinstance(targets, list) or not all(isinstance(d, str) for d in targets):
        raise ValueError("部门对比配置无效")
    rows = []
    for target in sorted(set(targets) - {origin}):
        if target not in roster or target.split(".")[0] != origin.split(".")[0]:
            continue
        token = workspace.scope.set(target)
        try:
            path = Path(workspace.path()).absolute()
        finally:
            workspace.scope.reset(token)
        try:
            # Read only the explicitly allowed aggregate. Never create peer stores.
            with closing(sqlite3.connect(path.as_uri()+"?mode=ro", uri=True, timeout=1)) as db:
                rows.append(dict(department=target, **usage(db, period)))
        except sqlite3.Error:
            rows.append(dict(department=target, unavailable=True))
    return rows


def planning_costs(db, period, cohort):
    """An empty call list is measured zero. A missing list is unmeasured."""
    costs = {}
    for job, key, status, usage_json in db.execute(
        """SELECT j.id, item.value, r.status, r.usage
        FROM jobs j JOIN planning_calls pc ON pc.job=j.id
        LEFT JOIN json_each(pc.ids) item
        LEFT JOIN resource_calls r ON r.id=item.value WHERE """ + cohort, (period,)
    ):
        costs.setdefault(job, Decimal(0))
        if key is None or status in ("denied", "skipped") or costs[job] is None:
            continue
        rows = json.loads(usage_json or "{}").get("rows", [])
        if status != "done" or not rows or any(r.get("estimated_cny") is None for r in rows):
            costs[job] = None
        else:
            costs[job] += sum(Decimal(r["estimated_cny"]) for r in rows)
    return costs


def group():
    return dict(total=0, done=0, manual=0, contacted=0, timed=0, saved=0,
                resolved=0, feedback=0, priced=0, cost=Decimal(0),
                matched=dict(count=0, manual=0, assisted=0, cost=Decimal(0),
                             missing_pair=0, missing_price=0, unresolved=0))


def amounts(row):
    matched = row["matched"]
    matched["planning_cny"] = format(matched.pop("cost"), "f")
    cost = row.pop("cost")
    row["known_cny"] = format(cost, "f")
    row["per_job_cny"] = (
        format(cost / row["total"], ".6f")
        if row["total"] and row["priced"] == row["total"] else None
    )
    return row


def report(db, period):
    tasks = Counter()
    feedback = dict(count=0, resolved=0, timed=0, saved=0, pairs=0, manual=0, assisted=0)
    scenes = Counter()
    cohort = "strftime('%Y-%m',j.created,'+8 hours')=?"
    costs = planning_costs(db, period, cohort)
    groups = defaultdict(group)
    department = group()
    waiting = []
    for job, status, scene, resolved, minutes, manual, assisted, route, asked, leaf in db.execute(
        """SELECT j.id,j.status,p.scenario,f.resolved,f.minutes,t.manual,t.assisted,
        json_extract(c.payload,'$.routing.path'), q.job IS NOT NULL,
        NOT EXISTS (SELECT 1 FROM context child WHERE json_extract(child.payload,'$.parent')=j.id)
        FROM jobs j LEFT JOIN plans p ON p.job=j.id
        LEFT JOIN context c ON c.job=j.id LEFT JOIN followups q ON q.job=j.id
        LEFT JOIN employee_feedback f ON f.job=j.id AND f.revision=(
          SELECT max(x.revision) FROM employee_feedback x WHERE x.job=j.id)
        LEFT JOIN paired_time t ON t.job=j.id AND t.revision=f.revision
        WHERE """ + cohort + " ORDER BY j.id", (period,)
    ):
        tasks[status] += 1
        scene = scene or "other"
        if status == "held" and leaf and route == "manual":
            waiting.append(dict(job=job, scene=scene, next_role="submitter" if asked else "reviewer"))
        for row in (groups[scene], department):
            row["total"] += 1
            row["manual"] += route == "manual"
            row["contacted"] += route == "manual" and asked
            if costs.get(job) is not None:
                row["priced"] += 1
                row["cost"] += costs[job]
            if status == "done":
                row["done"] += 1
                matched = row["matched"]
                if not resolved:
                    matched["unresolved"] += 1
                elif manual is None or assisted is None:
                    matched["missing_pair"] += 1
                elif costs.get(job) is None:
                    matched["missing_price"] += 1
                else:
                    matched["count"] += 1
                    matched["manual"] += manual
                    matched["assisted"] += assisted
                    matched["cost"] += costs[job]
                row["feedback"] += resolved is not None
                row["resolved"] += resolved == 1
                if minutes is not None:
                    row["timed"] += 1
                    row["saved"] += minutes
        if status == "done":
            scenes[scene or "other"] += 1
            if resolved is not None:
                feedback["count"] += 1
                feedback["resolved"] += resolved
                if minutes is not None:
                    feedback["timed"] += 1
                    feedback["saved"] += minutes
                if manual is not None:
                    feedback["pairs"] += 1
                    feedback["manual"] += manual
                    feedback["assisted"] += assisted

    failures = Counter()
    recovered = attempts = successes = 0
    for ok, seq, detail in db.execute(
        "SELECT a.ok,a.seq,a.detail FROM attempts a JOIN jobs j ON j.id=a.job WHERE " + cohort,
        (period,)
    ):
        attempts += 1
        successes += int(bool(ok))
        if not ok:
            failures[detail] += 1
        elif seq > 1:
            recovered += 1
    traces = defaultdict(list)
    outcomes = defaultdict(Counter)
    for name, state, ms in db.execute(
        "SELECT t.tool,t.outcome,t.ms FROM tool_trace t JOIN jobs j ON j.id=t.job WHERE " + cohort,
        (period,)
    ):
        traces[name].append(ms)
        outcomes[name][state] += 1
    tools = [dict(name=k, outcomes=outcomes[k], **latency(v)) for k, v in sorted(traces.items())]
    own = usage(db, period, True)
    return dict(
        period=period, department=workspace.scope.get() or "demo",
        tasks=tasks, total=sum(tasks.values()), recovered=recovered,
        attempts=attempts, successes=successes,
        failures=failures.most_common(), scenes=scenes, feedback=feedback, tools=tools,
        models=own, peers=peers(period),
        diagnosis=diagnosis.report(db, period, groups),
        value=dict(department=amounts(department), waiting=waiting,
                   scenes=[dict(scene=k, **amounts(v)) for k, v in sorted(groups.items())]),
    )
