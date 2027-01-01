"""A read-only per-project view of the queue. No customer text or assets."""

import time

LEASE_SECONDS = 150
BACKLOG_SECONDS = 60


def snapshot(db):
    now = time.time()
    running = waiting = failed = stale = 0
    oldest = 0
    alerts = []
    for row in db.execute("""SELECT p.id,p.status,p.started,p.attempt,q.queued,q.after
        FROM previews p LEFT JOIN queue q ON p.id=q.id
        WHERE p.status IN ('failed','running','queued')"""):
        reason = None
        if row["status"] == "running":
            running += 1
            age = max(0, int(now - row["started"]))
            if row["queued"] is None:
                if age >= BACKLOG_SECONDS:
                    reason = "manual"
            elif now - row["started"] > LEASE_SECONDS:
                reason = "expired"
                stale += 1
            elif age >= BACKLOG_SECONDS:
                reason = "slow"
        elif row["queued"] is None:
            if row["status"] == "failed":
                failed += 1
                reason = "failed"
            else:
                # Synchronous confirmation can precede a direct execute call.
                continue
        else:
            waiting += 1
            age = max(0, int(now - row["queued"]))
            oldest = max(oldest, age)
            if age >= BACKLOG_SECONDS:
                reason = "backlog"
            elif row["after"] > now:
                reason = "retry"
        if reason:
            alerts.append(dict(id=row["id"], reason=reason, attempt=row["attempt"]))
    alerts.sort(
        key=lambda x: (
            ["failed", "expired", "backlog", "slow", "retry", "manual"].index(
                x["reason"]
            ),
            x["id"],
        )
    )
    return dict(
        running=running,
        waiting=waiting,
        failed=failed,
        expired=stale,
        oldest_seconds=oldest,
        alerts=alerts[:20],
        total_alerts=len(alerts),
    )
