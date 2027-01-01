"""Only explicit submissions retain text. Review and export use live grants."""

import hashlib, json, secrets
from typing import Literal
from fastapi import HTTPException
from pydantic import BaseModel
import project_review, project_knowledge


class Correction(project_review.Request):
    review_id: str
    label: Literal["neutral", "contradiction", "entailment"]


class Decision(BaseModel, extra="forbid"):
    use: Literal["train", "evaluation", "rejected"]


def digest(*values):
    return hashlib.sha256(json.dumps(values, ensure_ascii=False).encode()).hexdigest()


def stamp(row, data):
    return digest(
        row["receipt"], row["plan"], data["premise"], data["claim"], data["line"]
    )


def bind(db, row, data, source, result):
    if not result.get("nli"):
        return result
    key = secrets.token_hex(16)
    db.execute(
        "INSERT INTO review_evidence VALUES(?,?,?,?,?)",
        (key, row["id"], source, stamp(row, data), result["nli"]["predicted"]),
    )
    return dict(result, review_id=key)


def submit(db, row, source, body):
    data = project_review.prepare(row, body)
    evidence = db.execute(
        "SELECT predicted FROM review_evidence WHERE id=? AND job=? AND source=? AND stamp=?",
        (body.review_id, row["id"], source, stamp(row, data)),
    ).fetchone()
    if not evidence or body.label == evidence["predicted"]:
        raise HTTPException(409, "请对照本次复核提出不同判断")
    pair = digest(source, data["premise"], data["claim"])
    if db.execute("SELECT 1 FROM review_samples WHERE pair=?", (pair,)).fetchone():
        raise HTTPException(409, "相同样本已经提交")
    db.execute(
        "INSERT INTO review_samples VALUES(?,?,?,?,?,?)",
        (body.review_id, pair, data["premise"], data["claim"], body.label, "pending"),
    )
    return dict(status="pending")


def samples(db, p, source, use, key=None, internal=False):
    sql = """SELECT s.*,e.predicted,e.job,e.stamp,v.plan,v.receipt,v.status,v.owner FROM review_samples s
    JOIN review_evidence e ON e.id=s.id JOIN previews v ON v.id=e.job WHERE e.source=? AND s.purpose=?"""
    args = [source, use]
    if key is not None:
        sql += " AND s.id=?"
        args.append(key)
    for r in db.execute(sql + " ORDER BY s.id", tuple(args)):
        plan = json.loads(r["plan"])
        if (
            r["status"] != "done"
            or r["owner"] not in p["members"]
            or not project_knowledge.valid(p, plan)
        ):
            continue
        if not any(
            stamp(r, dict(premise=r["premise"], claim=r["claim"], line=i)) == r["stamp"]
            for i in range(1, 4)
        ):
            continue
        item = dict(premise=r["premise"], claim=r["claim"], label=r["label"])
        if use == "pending" or internal:
            item.update(id=r["id"], predicted=r["predicted"])
        yield item
