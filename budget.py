"""Per-workspace admission ledger. SQLite integers are millionths of a yuan."""

import re
from datetime import datetime, timedelta, timezone
from decimal import ROUND_CEILING, Decimal

import governance

SCHEMA = """
CREATE TABLE IF NOT EXISTS budget_policy(
 id INTEGER PRIMARY KEY CHECK(id=1), revision INTEGER NOT NULL,
 ceiling INTEGER NOT NULL, per_stage INTEGER NOT NULL);
CREATE TABLE IF NOT EXISTS model_ledger(
 id INTEGER PRIMARY KEY, period TEXT NOT NULL, stage TEXT NOT NULL,
 reserved INTEGER NOT NULL, charged INTEGER, created DEFAULT CURRENT_TIMESTAMP);
CREATE INDEX IF NOT EXISTS model_period ON model_ledger(period);
"""
SCALE = 1_000_000


class BudgetExceeded(ValueError):
    pass


def month():
    return datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m")


def yuan(units):
    return format(Decimal(units) / SCALE, "f")


def units(value):
    if not re.fullmatch(r"[0-9]{1,9}(?:\.[0-9]{1,6})?", value):
        raise ValueError("请输入非负金额，整数最多九位，小数最多六位")
    return int(Decimal(value) * SCALE)


def policy(db):
    return db.execute(
        "SELECT revision,ceiling,per_stage FROM budget_policy WHERE id=1"
    ).fetchone()


def configure(db, expected, limit_cny, reserve_cny):
    limit, reserve = units(limit_cny), units(reserve_cny)
    if not reserve:
        raise ValueError("单阶段预留必须大于零")
    with db:
        db.execute("BEGIN IMMEDIATE")
        current = policy(db)
        if expected != (current[0] if current else 0):
            raise ValueError("预算已变更，请刷新后再保存")
        db.execute(
            "INSERT OR REPLACE INTO budget_policy VALUES(1,?,?,?)",
            (expected + 1, limit, reserve),
        )
        governance.log(
            db,
            "budget_changed",
            revision=expected + 1,
            previous={"limit_cny": yuan(current[1]), "reserve_cny": yuan(current[2])}
            if current
            else None,
            limit_cny=yuan(limit),
            reserve_cny=yuan(reserve),
        )
    return summary(db)


def summary(db):
    period = month()
    config = policy(db)
    if not config:
        return {"revision": 0, "period": period, "enabled": False}
    revision, limit, reserve = config
    stages = {}
    spent = held = unresolved = 0
    rows = db.execute(
        """SELECT stage,count(*),coalesce(sum(charged),0),
           coalesce(sum(CASE WHEN charged IS NULL THEN reserved ELSE 0 END),0),
           count(*)-count(charged) FROM model_ledger WHERE period=? GROUP BY stage""",
        (period,),
    )
    for stage, count, cost, pending, missing in rows:
        spent += cost
        held += pending
        unresolved += missing
        stages[stage] = {
            "attempts": count,
            "spent_cny": yuan(cost),
            "held_cny": yuan(pending),
        }
    balance = limit - spent - held
    return {
        "enabled": True,
        "stages": stages,
        "revision": revision,
        "period": period,
        "limit_cny": yuan(limit),
        "reserve_cny": yuan(reserve),
        "spent_cny": yuan(spent),
        "held_cny": yuan(held),
        "unsettled": unresolved,
        "remaining_cny": yuan(max(0, balance)),
        "over_cny": yuan(max(0, -balance)),
        "can_start": balance >= reserve,
    }


def reserve_stage(db, stage):
    # Serialize check + reserve only. Never wait for an external model under lock.
    with db:
        db.execute("BEGIN IMMEDIATE")
        return reserve_locked(db, stage)


def reserve_locked(db, stage):
    if not db.in_transaction:
        raise RuntimeError("Missing transaction")
    state = summary(db)
    if not state["enabled"]:
        return None
    if not state["can_start"]:
        raise BudgetExceeded("部门模型预算不足，请核对预留和月额度")
    return db.execute(
        "INSERT INTO model_ledger(period,stage,reserved) VALUES(?,?,?)",
        (state["period"], stage, units(state["reserve_cny"])),
    ).lastrowid


def settle(db, entry, usage):
    # Missing usage or worker errors leave the original reservation in place.
    if entry is None or any(row["estimated_cny"] is None for row in usage):
        return
    cost = sum((Decimal(row["estimated_cny"]) for row in usage), Decimal(0))
    if not cost.is_finite() or not 0 <= cost <= 999_999_999:
        raise ValueError("模型费用异常，保留预留额度")
    charged = int((cost * SCALE).to_integral_value(rounding=ROUND_CEILING))
    with db:
        db.execute(
            "UPDATE model_ledger SET charged=? WHERE id=? AND charged IS NULL",
            (charged, entry),
        )
