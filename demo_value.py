"""Synthetic reporting fixture. No employee text, model service or live database."""

import json
from decimal import Decimal
from contextlib import closing

import operations
import runtime


def seed(db, period):
    # Scene, status, handling, minutes saved, estimated planning cost in yuan.
    rows = [
        ("operations", "done", "model", 24, "0.06"),
        ("operations", "done", "model", 18, "0.04"),
        ("operations", "done", "rules", None, "0"),
        ("support", "done", "model", -6, "0.12"),
        ("support", "held", "manual", None, "0"),
        ("training", "done", "model", 12, "0.08"),
        ("training", "held", "manual", None, "0"),
        ("training", "pending", "rules", None, "0"),
    ]
    with db:
        for job, (scene, state, route, saved, fee) in enumerate(rows, 1):
            db.execute("INSERT INTO jobs(id,status,created) VALUES(?,?,?)",
                       (job, state, period + "-12 01:00:00"))
            db.execute("INSERT INTO plans VALUES(?,?,'[]')", (job, scene))
            db.execute("INSERT INTO context VALUES(?,?)",
                       (job, json.dumps({"routing": {"path": route}})))
            ids = []
            if fee != "0":
                ids.append(f"sample-{job}")
                usage = {"rows": [{"estimated_cny": fee, "output": 100,
                                   "input": int(Decimal(fee)*10000)-100}]}
                db.execute("""INSERT INTO resource_calls(id,period,status,stage,usage)
                              VALUES(?,?,'done','selector',?)""",
                           (ids[0], period, json.dumps(usage)))
            db.execute("INSERT INTO planning_calls VALUES(?,?)", (job, json.dumps(ids)))
            if saved is not None:
                db.execute("INSERT INTO employee_feedback VALUES(?,1,?,?,?,0)",
                           (job, saved > 0, saved, "" if saved > 0 else "需返工"))
                db.execute("INSERT INTO paired_time VALUES(?,1,30,?)", (job, 30-saved))
        db.execute("INSERT INTO followups VALUES(7,'请确认归档范围')")


if __name__ == "__main__":
    with closing(runtime.connect(":memory:")) as db:
        seed(db, "2026-12")
        report = operations.report(db, "2026-12")
        summary = report["value"]["department"]
        assert (summary["done"], summary["total"], summary["saved"]) == (5, 8, 48)
        assert summary["per_job_cny"] == "0.037500"
        assert [x["job"] for x in report["value"]["waiting"]] == [5, 7]
        with closing(runtime.connect(":memory:")) as earlier:
            seed(earlier, "2026-11")
            earlier.execute("UPDATE resource_calls SET usage='{}' WHERE id='sample-4'")
            partial = operations.report(earlier, "2026-11")
            assert partial["value"]["department"]["per_job_cny"] is None
            empty = operations.report(earlier, "2026-10")
        print(json.dumps({"complete": report, "partial": partial, "empty": empty},
                         indent=2, ensure_ascii=False))
