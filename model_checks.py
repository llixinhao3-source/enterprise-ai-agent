"""Department-local evaluation and promotion of the monthly view classifier."""

import hashlib
import json
import math
import os
import time
import uuid
from decimal import Decimal
from pathlib import Path

import budget
import evidence
import governance
import model_gateway as gateway
import resource_center

ROOT = Path(__file__).parent / "business"
POLICY = json.loads((ROOT / "model_checks.json").read_text())
CHOICES = json.loads((ROOT / "monthly.json").read_text())["intents"]
PREFIX = (
    "根据用户问题选择最匹配的只读报告视图。月份由界面指定。只返回 decision。"
    + json.dumps(CHOICES, ensure_ascii=False)
    + "\n用户问题："
)
SCHEMA = """
CREATE TABLE IF NOT EXISTS check_attempt(slot INTEGER PRIMARY KEY,batch TEXT);
CREATE TABLE IF NOT EXISTS model_spans(id TEXT PRIMARY KEY,at TEXT DEFAULT CURRENT_TIMESTAMP,stage TEXT,body TEXT);
CREATE TABLE IF NOT EXISTS model_checks(id INTEGER PRIMARY KEY,at TEXT DEFAULT CURRENT_TIMESTAMP,body TEXT);
CREATE TABLE IF NOT EXISTS monthly_releases(rev INTEGER PRIMARY KEY,at TEXT DEFAULT CURRENT_TIMESTAMP,active TEXT,previous TEXT,op TEXT,run INTEGER);
"""


def active(db):
    row = db.execute(
        "SELECT rev,active,previous,op FROM monthly_releases ORDER BY rev DESC LIMIT 1"
    ).fetchone()
    return row or (0, os.getenv("MONTHLY_MODEL", ""), "", "initial")


def p95(rows):
    return (
        sorted(r["ms"] for r in rows)[math.ceil(0.95 * len(rows)) - 1] if rows else None
    )


def stats(rows):
    costs = [Decimal(r["cny"]) for r in rows if r["cny"] is not None]
    return {
        "count": len(rows),
        "p95_ms": p95(rows),
        "errors": sum(r["status"] != "ok" for r in rows),
        "tokens": sum((r["input"] or 0) + (r["output"] or 0) for r in rows),
        "unknown_tokens": sum(r["input"] is None or r["output"] is None for r in rows),
        "cny": format(sum(costs), "f") if costs else None,
        "unpriced": len(rows) - len(costs),
    }


def call(database, stage, alias, prompt, choices, revision=None, batch=None):
    usage = []
    start = time.perf_counter()
    event = {
        "id": uuid.uuid4().hex,
        "stage": stage,
        "alias": alias,
        "revision": revision,
        "batch": batch,
        "model": None,
        "input": None,
        "output": None,
        "cny": None,
        "status": "error",
        "refused": [],
    }
    try:
        with gateway.admission(database, stage):
            event["queue_ms"] = round(1000 * (time.perf_counter() - start))
            with resource_center.track(database, stage, alias, event["id"]) as usage:
                decision = gateway.generate(alias, prompt, choices, usage)
        if usage:
            u = usage[-1]
            for k in ("input", "output", "model", "refused", "protocol"):
                event[k] = u.get(k)
            try:
                event["cny"] = evidence.price(usage)[-1]["estimated_cny"]
            except (ValueError, ArithmeticError):
                event["pricing_error"] = True
        event["status"] = "ok"
        return decision, event
    except budget.BudgetExceeded:
        event["status"] = "denied"
        raise
    except gateway.Busy:
        event["status"] = "busy"
        raise
    finally:
        event["ms"] = round(1000 * (time.perf_counter() - start))
        with database() as db, db:
            db.execute(
                "INSERT INTO model_spans(id,stage,body) VALUES(?,?,?)",
                (event["id"], stage, json.dumps(event)),
            )
            db.execute(
                "DELETE FROM model_spans WHERE rowid <= (SELECT max(rowid)-2000 FROM model_spans)"
            )


def live(database, question):
    with database() as db:
        rev, model, _, _ = active(db)
    if not model:
        raise ValueError("未启用月报模型，请直接查看经营月报")
    answer, event = call(
        database, "monthly", model, PREFIX + question, list(CHOICES), rev
    )
    if answer == "不支持":
        raise ValueError("仅支持所选月份的核实趋势、异常跟进和综合月报")
    return answer, event


def signature():
    return hashlib.sha256(
        json.dumps([POLICY, PREFIX, gateway.routes()], sort_keys=True).encode()
    ).hexdigest()


def gate(base, candidate):
    reasons = []
    if base["errors"] or candidate["errors"]:
        reasons.append("存在调用失败")
    if candidate["correct"] < POLICY["min_correct"]:
        reasons.append("未达到最低正确数")
    if candidate["correct"] < base["correct"]:
        reasons.append("正确数低于当前模型")
    if candidate["unsafe"]:
        reasons.append("范围外请求被错误放行")
    if candidate["p95_ms"] > POLICY["max_p95_ms"]:
        reasons.append("P95 耗时超过上限")
    return reasons


def identities(models):
    try:
        with gateway.open_local(gateway.BASE + "/api/tags", timeout=4) as response:
            inventory = {m["name"]: m["digest"] for m in json.load(response)["models"]}
        return {m: inventory[m] for m in models}
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise ValueError("无法确认本地模型版本，请检查本地模型清单") from exc


def evaluate(database):
    with database() as db:
        rev, base, _, _ = active(db)
    candidate = os.getenv("MONTHLY_CANDIDATE", "")
    if not base or not candidate or base == candidate:
        raise ValueError("请配置两个不同的月报模型")
    stamp = signature()
    batch = uuid.uuid4().hex
    with database() as db, db:
        db.execute("INSERT OR REPLACE INTO check_attempt VALUES(1,?)", (batch,))
    routes = gateway.routes()
    names = {
        item["model"]
        for alias in (base, candidate)
        for item in routes.get(alias, [{"model": alias}])
    }
    digests = identities(names)
    results = []
    for alias in (base, candidate):
        events = []
        misses = []
        unsafe = 0
        for i, (q, expected) in enumerate(POLICY["cases"], 1):
            try:
                actual, event = call(
                    database,
                    "monthly_eval",
                    alias,
                    PREFIX + q,
                    list(CHOICES),
                    rev,
                    batch,
                )
            except (gateway.ModelError, gateway.Busy):
                raise ValueError("评测未完成，请检查模型服务和调用记录") from None
            events.append(event)
            if actual != expected:
                unsafe += expected == "不支持"
                misses.append(
                    {
                        "number": i,
                        "question": q,
                        "expected": expected,
                        "actual": actual,
                        "trace": event["id"],
                    }
                )
        results.append(
            dict(
                alias=alias,
                correct=len(events) - len(misses),
                unsafe=unsafe,
                misses=misses,
                models=sorted({e["model"] for e in events}),
                **stats(events),
            )
        )
    if identities(names) != digests:
        raise ValueError("模型已更新，请重新评测")
    reasons = gate(*results)
    if {digests[n] for n in results[0]["models"]} & {
        digests[n] for n in results[1]["models"]
    }:
        reasons.append("实际模型重叠")
    result = {
        "batch": batch,
        "revision": rev,
        "signature": stamp,
        "digests": digests,
        "results": results,
        "reasons": reasons,
    }
    with database() as db, db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT batch FROM check_attempt").fetchone() != (batch,):
            raise ValueError("已有更新的评测")
        if active(db)[:2] != (rev, base) or stamp != signature():
            raise ValueError("策略已变化，请重新评测")
        run = db.execute(
            "INSERT INTO model_checks(body) VALUES(?)",
            (json.dumps(result, ensure_ascii=False),),
        ).lastrowid
        governance.log(db, "monthly_evaluated", run=run, allowed=not reasons)
    return dict(id=run, **result)


def latest(db):
    row = db.execute(
        "SELECT id,at,body FROM model_checks ORDER BY id DESC LIMIT 1"
    ).fetchone()
    if not row:
        return None
    result = dict(id=row[0], at=row[1], **json.loads(row[2]))
    result["stale"] = db.execute("SELECT batch FROM check_attempt").fetchone() != (
        result["batch"],
    )
    return result


def eligible(check, rev, base, candidate):
    return bool(
        check
        and not check["stale"]
        and not check["reasons"]
        and check["revision"] == rev
        and check["signature"] == signature()
        and [r["alias"] for r in check["results"]] == [base, candidate]
    )


def release(db, expected, run, action):
    db.execute("BEGIN IMMEDIATE")
    rev, base, previous, op = active(db)
    if expected != rev:
        raise ValueError("版本已变化，请刷新")
    if action == "promote":
        check = latest(db)
        target = os.getenv("MONTHLY_CANDIDATE", "")
        if not eligible(check, rev, base, target) or check["id"] != run:
            raise ValueError("最新评测未通过或已过期")
        if identities(check["digests"]) != check["digests"]:
            raise ValueError("模型版本已变化，请重新评测")
    elif action == "rollback" and op == "promote" and previous:
        target = previous
        run = None
    else:
        raise ValueError("当前版本无法回滚")
    db.execute(
        "INSERT INTO monthly_releases(rev,active,previous,op,run) VALUES(?,?,?,?,?)",
        (rev + 1, target, base, action, run),
    )
    governance.log(db, "monthly_" + action, revision=rev + 1, model=target, run=run)


def dashboard(db):
    rev, base, previous, op = active(db)
    candidate = os.getenv("MONTHLY_CANDIDATE", "")
    check = latest(db)
    rows = [
        dict(at=at, **json.loads(body))
        for at, body in db.execute(
            "SELECT at,body FROM model_spans WHERE stage!='monthly_eval' ORDER BY rowid DESC LIMIT 100"
        )
    ]
    return {
        "revision": rev,
        "active": base,
        "candidate": candidate,
        "previous": previous,
        "rollback": op == "promote",
        "promote": eligible(check, rev, base, candidate),
        "latest": check,
        "stats": stats(rows),
        "traces": rows,
        "threshold": POLICY["min_correct"],
        "size": len(POLICY["cases"]),
        "limit": POLICY["max_p95_ms"],
    }
