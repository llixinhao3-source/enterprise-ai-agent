"""Read-only department lookups and guarded withdrawal of studio requests."""

import json
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path

from pydantic import Field

import governance
import library
import service
import studio
from studio import Strict

CONFIG = json.loads((Path(__file__).parent / "business/intent_desk.json").read_text())


class Pair(studio.Bundle):
    preview: str = Field(min_length=1, max_length=100)


def coordinate(db, body):
    booking, note = body.items
    fields = []
    for request, name in zip(body.items, ("book", "notify"), strict=True):
        spec, _ = studio.prepare(db, request)
        template = CONFIG["templates"][name]
        if spec.key != template["key"] or spec.tool != template["tool"]:
            raise ValueError("组合业务与已发布配置不一致")
        fields.append([f.name for f in spec.fields])
    plan = service.dispatch(
        "booking_plan", {"values": booking.values, "fields": fields[0]}
    )
    target = fields[1][0]
    draft = service.dispatch(
        "notice_draft",
        {"plan": plan, "prefix": CONFIG["noticePrefix"], "body": note.values[target]},
    )
    if draft["draft"] != body.preview:
        raise ValueError("通知内容已变化，请重新核对")
    note = note.model_copy(update={"values": {**note.values, target: body.preview}})
    return studio.submit_many(db, [booking, note])


class Withdrawal(Strict):
    job: int = Field(gt=0)
    revision: int = Field(gt=0)
    approved: int = Field(ge=0)


def withdraw(db, body):
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            """SELECT j.status, json_extract(c.payload,'$.studio.revision') FROM jobs j
        JOIN context c ON c.job=j.id JOIN custody u ON u.job=j.id WHERE j.id=? AND u.owner=?""",
            (body.job, governance.owner()),
        ).fetchone()
        if (
            not row
            or row[0] != "pending"
            or row[1] != body.revision
            or governance.snapshot(db, body.job)["approved"] != body.approved
        ):
            raise ValueError("仅能撤回本人待审批且票数未变化的申请，请刷新核对")
        db.execute("UPDATE jobs SET status='withdrawn' WHERE id=?", (body.job,))
        governance.log(
            db,
            "studio_withdraw",
            body.job,
            revision=body.revision,
            approved=body.approved,
        )
    return {"job": body.job, "status": "withdrawn"}


def lookup(db, text):
    docs = {
        k: v
        for k, v in library.documents(db, CONFIG["library"]).items()
        if v["kind"] in ("department", "builtin")
        and v["title"] != CONFIG["metricTitle"]
    }
    hits = library.find(docs, text, [])
    return {
        "hits": [
            {"source": d["title"], "line": d["line"], "text": d["text"]} for d in hits
        ]
    }


def usage(db, today=None):
    today = today or datetime.now(timezone(timedelta(hours=8))).date()
    month = (today.replace(day=1) - timedelta(days=1)).strftime("%Y-%m")
    title = CONFIG["metricTitle"]
    rows = {}
    docs = library.documents(db, CONFIG["library"])
    for d in docs.values():
        if d["kind"] != "department" or d["title"] != title:
            continue
        line = d["text"]
        if not line.startswith(month):
            continue
        match = re.fullmatch(r"(\d{4}-\d{2}),([^,]+),(\d{1,8}),(\d{1,8})", line)
        if not match:
            raise ValueError("使用时段记录格式有误，请核对原始资料")
        _, room, used, total = match.groups()
        room = room.strip()
        if not room or room in rows or not int(total) or int(used) > int(total):
            raise ValueError("存在重复或无效的会议室记录，暂不计算")
        rows[room] = (int(used), int(total))
    used = sum(x[0] for x in rows.values())
    total = sum(x[1] for x in rows.values())
    return {
        "month": month,
        "source": title,
        "rooms": len(rows),
        "used": used,
        "total": total,
        "rate": round(100 * used / total, 2) if total else None,
    }
