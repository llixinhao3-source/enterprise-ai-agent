"""Month-first reconciliation and department-local issue follow-up."""

import hashlib
import json
import os
import re
import uuid
from datetime import date
from decimal import Decimal

import data_center as dc
import document_analysis as da
import governance
import model_gateway
import workspace

CONFIG = json.loads((dc.ROOT / "business/monthly.json").read_text())
SCHEMA = """
CREATE TABLE IF NOT EXISTS monthly_cases(
 id TEXT PRIMARY KEY,scene TEXT,period TEXT,ref TEXT,assignee TEXT,state TEXT,
 note TEXT,version INTEGER,initial TEXT,created TEXT DEFAULT CURRENT_TIMESTAMP,
 updated TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE UNIQUE INDEX IF NOT EXISTS monthly_open ON monthly_cases(scene,period,ref) WHERE state!='closed';
"""


def shift(period, n):
    if not re.fullmatch("[0-9]{4}-[0-9]{2}", period):
        raise ValueError("月份格式应为 YYYY-MM")
    start = date.fromisoformat(period + "-01")
    year, month = divmod(start.year * 12 + start.month - 1 + n, 12)
    if not 1 <= year <= 9999:
        raise ValueError("月份超出范围")
    return f"{year:04}-{month + 1:02}"


def split(scene, docs):
    grouped = {}
    missing = []
    for row in dc.report(scene, docs)["rows"]:
        refs = row["evidence"]
        dates = [da.metadata([ref], "date") for ref in refs]
        periods = {d[:7] for d, _ in dates if d}
        for ref, (d, reason) in zip(refs, dates, strict=True):
            if d:
                month = d[:7]
            elif reason == "日期缺失" and len(periods) == 1 and row["key"]:
                month = next(iter(periods))
            else:
                missing.append(
                    dict(
                        **ref,
                        reason="跨月归属不明" if len(periods) > 1 and not d else reason,
                    )
                )
                continue
            f = grouped.setdefault(month, {}).setdefault(
                ref["name"], {"rev": ref["rev"], "lines": []}
            )
            f["lines"].append([ref["location"], ref["text"]])
    return grouped, missing


def one(scene, grouped, period):
    report = dc.report(scene, grouped.get(period, {}))
    result = da.analyze({"scene": scene, "report": report, "files": []}, "全部记录")
    for row in result["rows"]:
        row["period"] = period
        row["fingerprint"] = hashlib.sha256(
            json.dumps([scene, period, row], sort_keys=True).encode()
        ).hexdigest()
    verified = report["counts"]["verified"]
    return {
        "month": period,
        "amount": report["total"] if verified else None,
        "verified": verified,
        "issues": len(result["rows"]) - verified,
        "rows": result["rows"],
    }


def change(now, base):
    if base is None or now is None:
        return "缺少核实数据"
    if not Decimal(base):
        return "基数为零"
    return f"{(Decimal(now) - Decimal(base)) * 100 / Decimal(base):+.2f}%"


def intent(question, database):
    alias = os.getenv("MONTHLY_MODEL", "")
    if not question:
        return "经营月报", "规则"
    if not alias:
        raise ValueError("未启用月报模型，请直接查看经营月报")
    choices = CONFIG["intents"]
    usage = []
    with model_gateway.admission(database, "monthly"):
        decision = model_gateway.generate(
            alias,
            "根据用户问题选择最匹配的只读报告视图。月份由界面指定。只返回 decision。"
            + json.dumps(choices, ensure_ascii=False)
            + "\n用户问题："
            + question,
            list(choices),
            usage,
        )
    if decision == "不支持":
        raise ValueError("仅支持所选月份的核实趋势、异常跟进和综合月报")
    return decision, usage[-1]["model"]


def members():
    if governance.identity.get()[1] == "demo":
        return CONFIG["demo_members"]
    return sorted(
        json.loads(os.getenv("WORKFLOW_MEMBERS", "{}")).get(workspace.scope.get(), {})
    )


def rights():
    member, role = governance.identity.get()
    return ("demo" if role == "demo" else member), role == "demo" or bool(
        member and role == "admin"
    )


def cases(db, scene):
    dc.rule(scene)
    user, admin = rights()
    cur = db.execute(
        """SELECT id,period,ref,assignee,state,note,version,created,updated,initial
    FROM monthly_cases WHERE scene=? AND (? OR assignee=?) ORDER BY rowid DESC""",
        (scene, admin, user),
    )
    items = []
    for row in cur:
        obj = dict(zip([c[0] for c in cur.description], row, strict=True))
        obj["original_status"] = json.loads(obj.pop("initial"))["label"]
        obj["label"] = CONFIG["states"][obj["state"]]
        obj["can_submit"] = obj["assignee"] == user and obj["state"] == "assigned"
        obj["can_review"] = (
            admin
            and obj["state"] == "submitted"
            and (user != obj["assignee"] or governance.identity.get()[1] == "demo")
        )
        items.append(obj)
    return items


def overview(db, scene, period, view, model):
    period = shift(period, 0)
    docs = dc.current(db, scene)
    grouped, missing = split(scene, docs)
    months = [one(scene, grouped, shift(period, n)) for n in (0, -1, -2, -12)]
    now, previous, _, year = months
    mom = change(now["amount"], previous["amount"])
    yoy = change(now["amount"], year["amount"])
    unit = dc.rule(scene)["unit"]
    value = now["amount"] + unit if now["amount"] is not None else "暂无数据"
    summary = f"{period} 核实合计 {value}，环比 {mom}，同比 {yoy}。本月有 {now['issues']} 组待核对。"
    user, admin = rights()
    return {
        "scene": scene,
        "period": period,
        "view": view,
        "model": model,
        "unit": unit,
        "summary": summary,
        "months": months,
        "mom": mom,
        "yoy": yoy,
        "excluded": missing,
        "unmatched": len(dc.report(scene, docs)["unmatched"]),
        "members": [
            m for m in members() if m != user or governance.identity.get()[1] == "demo"
        ]
        if admin
        else [],
        "cases": cases(db, scene),
    }


def lookup(db, scene, period, key):
    grouped, _ = split(scene, dc.current(db, scene))
    return next(
        (r for r in one(scene, grouped, shift(period, 0))["rows"] if r["key"] == key),
        None,
    )


def assign(db, scene, period, key, fingerprint, assignee):
    user, admin = rights()
    if (
        not admin
        or assignee not in members()
        or (user == assignee and governance.identity.get()[1] != "demo")
    ):
        raise ValueError("请选择本部门其他具名成员")
    db.execute("BEGIN IMMEDIATE")
    row = lookup(db, scene, period, key)
    if (
        not key
        or not row
        or row["status"] == "verified"
        or row["fingerprint"] != fingerprint
    ):
        raise ValueError("异常已变化，请刷新月报")
    if db.execute(
        "SELECT 1 FROM monthly_cases WHERE scene=? AND period=? AND ref=? AND state!='closed'",
        (scene, period, key),
    ).fetchone():
        raise ValueError("该异常已有待办")
    case = uuid.uuid4().hex
    db.execute(
        "INSERT INTO monthly_cases(id,scene,period,ref,assignee,state,note,version,initial) VALUES(?,?,?,?,?,'assigned','',1,?)",
        (case, scene, period, key, assignee, json.dumps(row, ensure_ascii=False)),
    )
    governance.log(db, "monthly_assigned", scene=scene, case=case, assignee=assignee)
    return cases(db, scene)


def advance(db, scene, case, expected, action, note):
    db.execute("BEGIN IMMEDIATE")
    entry = next((x for x in cases(db, scene) if x["id"] == case), None)
    if not entry or entry["version"] != expected:
        raise ValueError("待办不存在或已变化")
    if action == "submit":
        if not entry["can_submit"] or not note.strip():
            raise ValueError("请由接单人填写处理说明")
        state = "submitted"
    else:
        if not entry["can_review"]:
            raise ValueError("需由其他管理员复核")
        if action == "close":
            row = lookup(db, scene, entry["period"], entry["ref"])
            if not row or row["status"] != "verified":
                raise ValueError("最新资料仍未核实，不能办结")
            state = "closed"
            note = entry["note"]
        elif action == "return" and note.strip():
            state = "assigned"
        else:
            raise ValueError("请填写退回原因")
    db.execute(
        "UPDATE monthly_cases SET state=?,note=?,version=version+1,updated=CURRENT_TIMESTAMP WHERE id=?",
        (state, note.strip(), case),
    )
    governance.log(
        db, "monthly_" + action, scene=scene, case=case, version=expected + 1
    )
    return cases(db, scene)
