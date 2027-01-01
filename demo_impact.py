"""Fictional records only. No real identities, payroll or live database."""

import json
from contextlib import closing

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
                db.execute(
                    "INSERT INTO context VALUES(?,?)",
                    (job, json.dumps({"routing": {"path": route}})),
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
                usage = (
                    {}
                    if cost is None and n == 0
                    else {"rows": [{"estimated_cny": cost or "0.50"}]}
                )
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
