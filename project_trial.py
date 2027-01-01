"""Opt-in request-level trial. Allocation is independent of employee text."""

import json, time
from decimal import Decimal
from typing import Literal
from fastapi import HTTPException
from pydantic import BaseModel, Field


class Switch(BaseModel, extra="forbid"):
    expected: int = Field(ge=0)
    percent: Literal[0, 5, 10, 20]


def latest(db, base):
    r = db.execute(
        "SELECT * FROM trials WHERE base=? ORDER BY seq DESC LIMIT 1", (base,)
    ).fetchone()
    return dict(r) if r else dict(seq=0, percent=0, reason="default")


def change(db, base, actor, s, reason="manual"):
    prev = latest(db, base)
    if prev["seq"] != s.expected or bool(s.percent) == bool(prev["percent"]):
        raise HTTPException(409, "策略已变化，请刷新或先停止当前试验")
    db.execute(
        "INSERT INTO trials VALUES(?,?,?,?,?,?)",
        (base, s.expected + 1, s.percent, actor, time.time(), reason),
    )


def allocation(db, base, key):
    row = latest(db, base)
    if row["percent"]:
        return dict(
            seq=row["seq"],
            arm="candidate" if int(key[:8], 16) % 100 < row["percent"] else "control",
        )


def verify(db, base, gate):
    if (
        gate.get("result") == "trial_accept"
        and latest(db, base)["seq"] != gate["trial"]["seq"]
    ):
        raise HTTPException(409, "试验已停止，请重新提交")


def incident(db, base, actor, plan, category):
    if category not in ("source", "copy"):
        return False
    for entry in plan["routing"].get("usage", []):
        gate = entry.get("gate", {})
        if (
            gate.get("result") == "trial_accept"
            and latest(db, base)["seq"] == gate["trial"]["seq"]
        ):
            change(
                db,
                base,
                actor,
                Switch(expected=gate["trial"]["seq"], percent=0),
                category,
            )
            return True
    return False


def dashboard(db, base, eligible):
    current = latest(db, base)
    seq = current["seq"] if current["percent"] else max(0, current["seq"] - 1)
    arms = {
        name: dict(total=0, asked=0, relaxed=0, done=0, issues=0)
        for name in ("control", "candidate")
    }
    cost = Decimal(0)
    unknown = done = rework = 0
    for r in db.execute(
        """SELECT i.usage,i.estimate,r.result,p.status AS direct,
    q.status AS child,f.category AS direct_issue,g.category AS child_issue
    FROM requests r LEFT JOIN inference i ON r.id=i.key
    LEFT JOIN previews p ON p.id=r.id LEFT JOIN feedback f ON f.job=p.id
    LEFT JOIN followups a ON a.id=r.id LEFT JOIN previews q ON q.id=a.job
    LEFT JOIN feedback g ON g.job=q.id WHERE r.source=?""",
        (base,),
    ):
        done += r["direct"] == "done"
        rework += r["direct_issue"] not in (None, "accepted")
        if not r["usage"]:
            continue
        if r["estimate"] is None:
            unknown += 1
        else:
            cost += Decimal(r["estimate"])
        entries = json.loads(r["usage"])
        gate = entries[-1].get("gate", {}) if entries else {}
        trial = gate.get("trial")
        if not trial or trial["seq"] != seq:
            continue
        arm = arms[trial["arm"]]
        arm["total"] += 1
        arm["asked"] += r["result"] == "uncertain"
        arm["relaxed"] += gate["result"] == "trial_accept" and r["result"] == "saved"
        arm["done"] += "done" in (r["direct"], r["child"])
        arm["issues"] += (r["direct_issue"] or r["child_issue"]) not in (
            None,
            "accepted",
        )
    return dict(
        eligible=eligible,
        seq=current["seq"],
        percent=current["percent"],
        reason=current["reason"],
        experiment=seq,
        arms=arms,
        done=done,
        rework=rework,
        priced=str(cost),
        unknown=unknown,
    )


class Inputs(BaseModel, extra="forbid"):
    before: Decimal = Field(ge=0, le=100000)
    after: Decimal = Field(ge=0, le=100000)
    wage: Decimal = Field(ge=0, le=100000)
    redo: Decimal = Field(ge=0, le=100000)
    equipment: Decimal = Field(ge=0, le=100000000)
    unpriced: Decimal | None = Field(default=None, ge=0, le=100000000)


def calculate(d, x):
    if d["unknown"] and x.unpriced is None:
        raise HTTPException(422, "请补充未定价推理的总费用")
    if not d["unknown"] and x.unpriced:
        raise HTTPException(422, "当前没有未定价推理，请刷新")
    rate = x.wage / 60
    baseline = d["done"] * x.before * rate
    labor = d["done"] * x.after * rate
    rework = d["rework"] * x.redo * rate
    models = Decimal(d["priced"]) + (x.unpriced or 0)
    total = labor + rework + models + x.equipment
    net = baseline - total
    return dict(
        done=d["done"],
        rework_count=d["rework"],
        **{
            k: format(v, ".2f")
            for k, v in dict(
                baseline=baseline,
                labor=labor,
                rework=rework,
                models=models,
                equipment=x.equipment,
                total=total,
                net=net,
            ).items()
        },
        roi=format(100 * net / total, ".1f") if total else None,
    )
