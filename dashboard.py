"""Read-only views of job cohorts, outstanding work and the monthly ledger."""

import json
from collections import Counter
from datetime import UTC, datetime, timedelta, timezone

import budget
import governance
import quality

LOCAL = timezone(timedelta(hours=8))
STATES = ("done", "pending", "held", "failed", "rejected", "queued")
VISIBLE = "(?='' OR j.id IN (SELECT job FROM custody WHERE owner=?))"


def report(db, days, status, offset, now=None):
    now = (now or datetime.now(LOCAL)).astimezone(LOCAL)
    dates = [
        (now.date() - timedelta(days=n)).isoformat() for n in reversed(range(days))
    ]
    start = datetime.fromisoformat(dates[0]).replace(tzinfo=LOCAL)
    scope = (governance.private(),) * 2
    params = (
        *scope,
        start.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S"),
        now.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S"),
    )
    cohort = VISIBLE + " AND j.created BETWEEN ? AND ?"
    trend = {d: {"date": d, "total": 0, "done": 0} for d in dates}
    counts = Counter(dict.fromkeys(STATES, 0))
    scenarios = {}
    rows = db.execute(
        """SELECT date(j.created,'+8 hours'),coalesce(p.scenario,'other'),j.status,count(*)
        FROM jobs j LEFT JOIN plans p ON p.job=j.id WHERE """
        + cohort
        + " GROUP BY 1,2,3",
        params,
    )
    for day, name, state, n in rows:
        counts[state] += n
        trend[day]["total"] += n
        group = scenarios.setdefault(name, {"scenario": name, "total": 0, "done": 0})
        group["total"] += n
        if state == "done":
            trend[day]["done"] += n
            group["done"] += n

    # Backlog remains visible even when it predates the reporting window.
    backlog = dict.fromkeys(("pending", "held", "failed", "queued"), 0)
    backlog.update(
        db.execute(
            "SELECT j.status,count(*) FROM jobs j WHERE "
            + VISIBLE
            + " AND j.status IN ('pending','held','failed','queued') GROUP BY j.status",
            scope,
        )
    )
    rows = db.execute(
        """SELECT j.id,p.scenario,j.created,c.payload,
        (SELECT detail FROM attempts WHERE job=j.id ORDER BY seq DESC LIMIT 1),
        (SELECT count(*) FROM votes WHERE job=j.id),coalesce(u.required,1)
        FROM jobs j LEFT JOIN plans p ON j.id=p.job
        LEFT JOIN custody u ON u.job=j.id LEFT JOIN context c ON c.job=j.id WHERE """
        + VISIBLE
        + " AND j.status=? ORDER BY j.created,j.id LIMIT 8 OFFSET ?",
        (*scope, status, offset),
    )
    tasks = []
    for job, scenario, created, payload, detail, votes, required in rows:
        age = now - datetime.fromisoformat(created).replace(tzinfo=UTC)
        reason = f"已同意 {votes}/{required}"
        if status == "held":
            reason = (json.loads(payload or "{}") or {}).get("reason") or "复核暂停"
        elif status == "failed":
            reason = detail or "执行失败"
        tasks.append(
            {
                "job": job,
                "scenario": scenario,
                "age_minutes": max(0, int(age.total_seconds() / 60)),
                "reason": reason,
            }
        )

    n, ok, ms, recovered = db.execute(
        """SELECT count(*),coalesce(sum(a.ok),0),avg(a.ms),
        coalesce(sum(CASE WHEN a.seq>1 AND a.ok=1 THEN 1 ELSE 0 END),0)
        FROM attempts a JOIN jobs j ON j.id=a.job WHERE """
        + cohort,
        params,
    ).fetchone()
    failures = db.execute(
        """SELECT a.detail,count(*) FROM attempts a JOIN jobs j ON j.id=a.job
        WHERE a.ok=0 AND """
        + cohort
        + " GROUP BY a.detail ORDER BY count(*) DESC,a.detail LIMIT 5",
        params,
    )
    tokens = {"input": 0, "output": 0, "unknown": 0, "calls": 0}
    for (payload,) in db.execute(
        "SELECT c.payload FROM context c JOIN jobs j ON j.id=c.job WHERE " + cohort,
        params,
    ):
        for row in (json.loads(payload) or {}).get("usage", []):
            tokens["calls"] += row.get("calls", 1)
            if row.get("input") is None or row.get("output") is None:
                tokens["unknown"] += 1
            for field in ("input", "output"):
                tokens[field] += row.get(field) or 0
    responses = db.execute(
        """SELECT f.job,f.resolved,f.minutes FROM employee_feedback f
        JOIN jobs j ON j.id=f.job WHERE f.revision=(SELECT max(x.revision) FROM employee_feedback x WHERE x.job=f.job)
        AND """
        + cohort
        + " ORDER BY f.at DESC",
        params,
    ).fetchall()
    return {
        "outcomes": {
            "count": len(responses),
            "resolved": sum(r[1] for r in responses),
            "timed": sum(r[2] is not None for r in responses),
            "minutes": sum(r[2] or 0 for r in responses),
            "unresolved": [job for job, ok, _ in responses if not ok][:8],
        },
        "as_of": now.isoformat(timespec="seconds"),
        "days": days,
        "personal": bool(scope[0]),
        "counts": counts,
        "total": sum(counts.values()),
        "trend": list(trend.values()),
        "scenarios": sorted(
            scenarios.values(), key=lambda r: (-r["total"], r["scenario"])
        ),
        "backlog": backlog,
        "tasks": tasks,
        "status": status,
        "offset": offset,
        "execution": {
            "attempts": n,
            "success": ok,
            "rate": round(ok * 100 / n, 1) if n else None,
            "mean_ms": round(ms, 2) if n else None,
            "recovered": recovered,
            "failures": list(failures),
        },
        "tokens": tokens,
        "quality": quality.report(db, cohort, params),
        "budget": None if scope[0] else budget.summary(db),
    }
