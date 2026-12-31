"""One department database per workspace. No prompts or credentials in usage records."""

import json
import os
import uuid
import time
from contextlib import contextmanager
from decimal import Decimal
from pathlib import Path

import budget
import evidence
import governance

ROOT = Path(__file__).parent / "business"
STAGES = json.loads((ROOT / "resources.json").read_text())
SCENES = json.loads((ROOT / "scenarios.json").read_text())
SCHEMA = """
CREATE TABLE IF NOT EXISTS resource_rules(subject TEXT PRIMARY KEY, revision INTEGER, cap INTEGER, stages TEXT, routes TEXT);
CREATE TABLE IF NOT EXISTS resource_calls(id TEXT PRIMARY KEY, period TEXT, member TEXT, role TEXT, stage TEXT, alias TEXT, ledger INTEGER, status TEXT, usage TEXT, at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE INDEX IF NOT EXISTS resource_count ON resource_calls(period,member,status);
"""


def members():
    import workspace

    if governance.identity.get()[1] == "demo":
        return ["@demo"]
    return sorted(
        json.loads(os.getenv("WORKFLOW_MEMBERS", "{}")).get(workspace.scope.get(), {})
    )


def rule(db, subject):
    row = db.execute(
        "SELECT revision,cap,stages,routes FROM resource_rules WHERE subject=?",
        (subject,),
    ).fetchone()
    if not row:
        return {"revision": 0, "cap": None, "stages": list(STAGES), "routes": {}}
    return {
        "revision": row[0],
        "cap": row[1],
        "stages": json.loads(row[2]),
        "routes": json.loads(row[3]),
    }


def configure(db, subject, expected, cap, stages, routes):
    import model_gateway

    if subject != "*" and subject not in members():
        raise ValueError("请选择本部门成员")
    if set(stages) - STAGES.keys() or len(set(stages)) != len(stages):
        raise ValueError("业务权限无效")
    if routes and (
        subject != "*"
        or set(routes) - SCENES.keys()
        or set(routes.values()) - model_gateway.routes().keys()
    ):
        raise ValueError("请选择已登记的部门文件复核路由")
    with db:
        db.execute("BEGIN IMMEDIATE")
        if rule(db, subject)["revision"] != expected:
            raise ValueError("策略已变更，请刷新")
        db.execute(
            "INSERT OR REPLACE INTO resource_rules VALUES(?,?,?,?,?)",
            (subject, expected + 1, cap, json.dumps(stages), json.dumps(routes)),
        )
        governance.log(
            db,
            "resource_policy",
            subject=subject,
            revision=expected + 1,
            cap=cap,
            stages=stages,
            routes=routes,
        )


def document_model(db, scene):
    import model_gateway

    route = rule(db, "*")["routes"].get(scene)
    if route and route not in model_gateway.routes():
        raise ValueError("已选文件复核路由被移除，请更新配置")
    return route or os.getenv("DOCUMENT_MODEL", "")


def count(db, period, subject):
    return db.execute(
        "SELECT count(*) FROM resource_calls WHERE period=? AND (?='*' OR member=?) AND status NOT IN ('denied','skipped')",
        (period, subject, subject),
    ).fetchone()[0]


def begin(db, stage, alias, trace):
    name, role = governance.identity.get()
    member = name or "@" + role
    with db:
        db.execute("BEGIN IMMEDIATE")
        period = budget.month()
        denial = ""
        for subject in ("*", member):
            policy = rule(db, subject)
            if stage not in policy["stages"]:
                denial = "该业务未获模型使用权限"
            elif (
                policy["cap"] is not None
                and count(db, period, subject) >= policy["cap"]
            ):
                denial = ("部门" if subject == "*" else "个人") + "本月调用次数已用完"
            if denial:
                break
        ticket = None
        if not denial:
            try:
                ticket = budget.reserve_locked(db, stage)
            except budget.BudgetExceeded as exc:
                denial = str(exc)
        db.execute(
            "INSERT INTO resource_calls(id,period,member,role,stage,alias,ledger,status,usage) VALUES(?,?,?,?,?,?,?,?,?)",
            (
                trace,
                period,
                member,
                role,
                stage,
                alias,
                ticket,
                "denied" if denial else "running",
                json.dumps({"reason": denial}),
            ),
        )
    if denial:
        raise budget.BudgetExceeded(denial)
    return ticket


@contextmanager
def track(database, stage, alias="", trace=None):
    trace = trace or uuid.uuid4().hex
    with database() as db:
        ticket = begin(db, stage, alias, trace)
    rows = []
    started = time.perf_counter()
    status = "failed"
    try:
        yield rows
        status = (
            "skipped"
            if not rows and stage in {"selector", "reviewer", "retriever"}
            else "done"
        )
    finally:
        elapsed = round(1000 * (time.perf_counter() - started), 2)
        clean = [
            {
                k: r.get(k)
                for k in ("kind", "model", "input", "output", "calls", "refused")
            }
            for r in rows
        ]
        try:
            evidence.price(clean)
        except (ArithmeticError, ValueError):
            for item in clean:
                item["estimated_cny"] = None
        with database() as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute(
                "UPDATE resource_calls SET status=?,usage=? WHERE id=?",
                (status, json.dumps({"rows": clean, "elapsed_ms": elapsed}), trace),
            )
            if status == "skipped" or (status == "done" and rows):
                budget.settle(db, ticket, clean)


def summary(db):
    import model_gateway

    period = budget.month()
    people = ["*", *members()]
    policies = {
        who: dict(**rule(db, who), used=count(db, period, who)) for who in people
    }
    audit = []
    totals = {"tokens": 0, "unknown": 0, "denied": 0, "failed": 0, "switched": 0}
    amount = Decimal(0)
    for i, (trace, at, member, role, stage, alias, status, body) in enumerate(
        db.execute(
            "SELECT id,at,member,role,stage,alias,status,usage FROM resource_calls WHERE period=? ORDER BY rowid DESC",
            (period,),
        )
    ):
        usage = json.loads(body)
        totals["denied"] += status == "denied"
        totals["failed"] += status == "failed"
        if status not in ("denied", "skipped") and not usage.get("rows"):
            totals["unknown"] += 1
        for row in usage.get("rows", []):
            totals["tokens"] += (row["input"] or 0) + (row["output"] or 0)
            totals["switched"] += bool(row["refused"])
            if row["estimated_cny"] is None:
                totals["unknown"] += 1
            else:
                amount += Decimal(row["estimated_cny"])
        if i < 100:
            audit.append(
                dict(
                    id=trace,
                    at=at,
                    member=member,
                    role=role,
                    stage=stage,
                    alias=alias,
                    status=status,
                    **usage,
                )
            )
    return {
        "period": period,
        "policies": policies,
        "stages": STAGES,
        "scenes": {k: v["title"] for k, v in SCENES.items()},
        "routes": list(model_gateway.routes()),
        "audit": audit,
        "totals": dict(**totals, known_cny=format(amount, "f")),
        "budget": budget.summary(db),
    }
