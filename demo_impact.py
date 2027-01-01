"""Fictional records only. No real identities, payroll or live database."""

import json
from contextlib import closing
from decimal import Decimal

import impact
import runtime


def sample(name, counts):
    with closing(runtime.connect(":memory:")) as db:
        months = []
        for i, (
            total,
            done,
            manual,
            asked,
            active,
            paired,
            standard,
            assisted,
            cost,
        ) in enumerate(counts):
            period = ["2026-11", "2026-12"][i]
            for n in range(total):
                job = i * 1000 + n + 1
                route = (
                    "manual" if n < manual else "ask" if n < manual + asked else "rules"
                )
                db.execute(
                    "INSERT INTO jobs(id,status,created) VALUES(?,?,?)",
                    (job, "done" if n < done else "held", period + "-11 02:00:00"),
                )
                db.execute("INSERT INTO custody VALUES(?,?,1)", (job, str(n % active)))
                model = "轻量模型" if n % 4 else "标准模型"
                # Preserve the historical total while splitting spend by model.
                unit = Decimal(cost or "0.50")
                price = unit + (Decimal("0.10") if n % 2 == 0 else Decimal("-0.10"))
                missing = cost is None and n == 0
                call = {
                    "kind": "generation",
                    "model": model,
                    "estimated_cny": None if missing else str(price),
                }
                db.execute(
                    "INSERT INTO context VALUES(?,?)",
                    (job, json.dumps({"routing": {"path": route}, "usage": [call]})),
                )
                if n < done and n % 2 == 0:
                    role = "admin" if n < manual else "worker"
                    state = "retry" if n % 14 == 0 else "done"
                    db.execute(
                        "INSERT INTO connector_outbox(job,name,state) VALUES(?,'calendar',?)",
                        (job, state),
                    )
                    db.execute(
                        "INSERT INTO audit(role,member,action,job,detail) VALUES(?,'sample','connector_attempt',?,?)",
                        (role, job, json.dumps({"state": state})),
                    )
                if n < paired:
                    db.execute(
                        "INSERT INTO employee_feedback VALUES(?,1,?,?,?,0)",
                        (job, int(n % 10 != 0), standard - assisted, ""),
                    )
                    db.execute(
                        "INSERT INTO paired_time VALUES(?,1,?,?)",
                        (job, standard, assisted),
                    )
                usage = {} if missing else {"rows": [call]}
                db.execute(
                    "INSERT INTO resource_calls(id,period,status,stage,usage) VALUES(?,?,'done','selector',?)",
                    (str(job), period, json.dumps(usage)),
                )
            months.append(impact.snapshot(db, period, {str(j) for j in range(20)}))
        return {"department": name, "months": months}


def run():
    return {
        "period": "2026-12",
        "departments": [
            sample(
                "运营部",
                [
                    (80, 60, 20, 8, 12, 40, 24, 18, "0.50"),
                    (100, 90, 12, 10, 17, 60, 24, 12, "0.40"),
                ],
            ),
            sample(
                "售后部",
                [
                    (70, 54, 9, 6, 11, 35, 15, 12, "0.40"),
                    (80, 62, 16, 9, 12, 45, 15, 17, "0.55"),
                ],
            ),
            sample(
                "培训部",
                [
                    (20, 16, 3, 2, 5, 10, 30, 18, "0.50"),
                    (28, 21, 5, 4, 6, 12, 30, 16, None),
                ],
            ),
        ],
    }


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
