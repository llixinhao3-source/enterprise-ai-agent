"""Project-specific trace projections. Never export prompts, files or review notes."""

import json
from fastapi import HTTPException

SELECT = """SELECT r.id,r.at,r.owner,r.flow,r.edition,r.parent,COALESCE(p.status,NULLIF(f.outcome,''),r.result) AS state
FROM requests r LEFT JOIN previews p ON p.id=r.id LEFT JOIN followups f ON f.id=r.id WHERE r.source=?"""


def recent(db, source):
    return [
        dict(r) for r in db.execute(SELECT + " ORDER BY r.at DESC LIMIT 50", (source,))
    ]


def detail(db, source, key):
    row = db.execute(SELECT + " AND r.id=?", (source, key)).fetchone()
    if not row:
        raise HTTPException(404, "没有对应的任务记录")
    data = dict(row)
    answer = db.execute(
        "SELECT outcome,job FROM followups WHERE id=?", (key,)
    ).fetchone()
    if answer and answer["outcome"]:
        data.update(state=answer["outcome"], child=answer["job"])
    job = db.execute("SELECT plan,receipt FROM previews WHERE id=?", (key,)).fetchone()
    if job:
        plan = json.loads(job["plan"])
        receipt = json.loads(job["receipt"] or "{}")
        data.update(
            title=plan["title"],
            template=plan["routing"].get("template"),
            via=plan["routing"]["via"],
            selection=plan["routing"].get("selection"),
            review=plan["review"],
            branch=plan["branch"],
            references=[
                dict(id=r["id"], digest=r["digest"], revision=r.get("revision", 0))
                for r in plan["refs"]
            ],
            inspection=plan["check"]["state"],
            evidence=plan.get("evidence"),
            structure=plan["check"].get("structure"),
            shot_review=receipt.get("shot_review"),
            checks=[x["name"] for x in plan["checks"]],
            receipt={
                k: receipt[k]
                for k in ("attempt", "sha256", "render_ms", "points")
                if k in receipt
            },
        )
    metered = db.execute(
        "SELECT usage,estimate FROM inference WHERE key=?", (key,)
    ).fetchone()
    if metered:
        data["usage"] = [
            {
                k: x[k]
                for k in ("model", "alias", "input", "output", "decision_gap", "gate")
                if k in x
            }
            for x in json.loads(metered["usage"])
        ]
        data["estimated_cny"] = metered["estimate"]
    credit = db.execute(
        "SELECT alias,units,period FROM credits WHERE job=?", (key,)
    ).fetchone()
    if credit:
        data["credit"] = dict(credit)
    data["events"] = [
        dict(
            event=e["event"],
            actor=e["actor"],
            at=e["at"],
            offset_ms=round((e["at"] - row["at"]) * 1000),
        )
        for e in db.execute(
            "SELECT event,actor,at FROM events WHERE job=? ORDER BY rowid", (key,)
        )
    ]
    return data
