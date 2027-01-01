"""Department-scoped local connectors. Never accepts URLs, commands or SQL."""

import asyncio
import json
import re
import sys
import time
from copy import deepcopy
from datetime import date
from pathlib import Path

import connector_queue as scheduler
import governance
import tool_gateway

CONFIG = json.loads(
    Path(__file__).with_name("business").joinpath("connectors.json").read_text()
)
CATALOG = CONFIG["catalog"]
SCHEMA = scheduler.SCHEMA + """
CREATE TABLE IF NOT EXISTS connector_registry(
 name TEXT PRIMARY KEY, enabled INTEGER, revision INTEGER);
CREATE TABLE IF NOT EXISTS connector_outbox(
 job INTEGER PRIMARY KEY, name TEXT, attempts INTEGER DEFAULT 0, state TEXT DEFAULT 'ready',
 detail TEXT DEFAULT '', receipt TEXT);
CREATE TABLE IF NOT EXISTS connector_slots(
 job INTEGER PRIMARY KEY,room TEXT, day TEXT, start TEXT, end TEXT);
CREATE INDEX IF NOT EXISTS slot_day ON connector_slots(room,day);
"""


def registry(db):
    return {
        name: {"enabled": bool(on), "revision": revision}
        for name, on, revision in db.execute(
            "SELECT name,enabled,revision FROM connector_registry"
        )
    }


def configure(db, name, enabled, revision):
    if name not in CATALOG:
        raise ValueError("未知连接器")
    with db:
        db.execute("BEGIN IMMEDIATE")
        if registry(db).get(name, {}).get("revision", 0) != revision:
            raise ValueError("设置已变化，请刷新")
        db.execute(
            "INSERT OR REPLACE INTO connector_registry VALUES(?,?,?)",
            (name, enabled, revision + 1),
        )
        governance.log(
            db,
            "connector_configured",
            name=name,
            enabled=enabled,
            revision=revision + 1,
        )
    return registry(db)


def available(db, name, fields):
    return (
        name in CATALOG
        and registry(db).get(name, {}).get("enabled", False)
        and set(CATALOG[name]["fields"]) <= set(fields)
    )


def enqueue(db, job):
    row = db.execute(
        "SELECT json_extract(payload,'$.studio.connector') FROM context WHERE job=?",
        (job,),
    ).fetchone()
    if row and row[0]:
        db.execute("INSERT INTO connector_outbox(job,name) VALUES(?,?)", (job, row[0]))
        scheduler.enqueue(db, job, row[0])
        governance.log(db, "connector_queued", job, name=row[0])


def history(db, job):
    row = db.execute(
        "SELECT name,attempts,state,detail,receipt FROM connector_outbox WHERE job=?",
        (job,),
    ).fetchone()
    if not row:
        return None
    name, attempts, state, detail, receipt = row
    return {
        "schedule": scheduler.info(db, job),
        "events": [
            {"at": at, **json.loads(payload)}
            for at, payload in db.execute(
                "SELECT at,detail FROM audit WHERE job=? AND action='connector_attempt' ORDER BY seq",
                (job,),
            )
        ],
        "name": name,
        "attempts": attempts,
        "state": state,
        "detail": detail,
        "receipt": json.loads(receipt) if receipt else None,
    }


class Conflict(ValueError):
    pass


def slot(values):
    room, day, period = (values[k].strip() for k in CATALOG["calendar"]["fields"])
    try:
        if date.fromisoformat(day).isoformat() != day:
            raise ValueError()
    except ValueError:
        raise Conflict("会议日期需为有效的 YYYY-MM-DD") from None
    parts = re.fullmatch(
        r"((?:[01]\d|2[0-3]):[0-5]\d)\s*[-至]\s*((?:[01]\d|2[0-3]):[0-5]\d)", period
    )
    if not parts or parts[1] >= parts[2]:
        raise Conflict("时段请使用 14:00-15:00 格式，结束须晚于开始")
    return room.casefold(), day, parts[1], parts[2]


async def catalog_call(code):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    params = StdioServerParameters(
        command=sys.executable,
        args=[str(Path(__file__).with_name("connector_peer.py"))],
    )
    async with (
        stdio_client(params) as (reader, writer),
        ClientSession(reader, writer) as client,
    ):
        await client.initialize()
        reply = await client.call_tool("product", {"code": code})
        if reply.isError:
            raise RuntimeError("MCP error")
        return json.loads(reply.content[0].text)


def invoke(db, job, name, body, values):
    if name == "calendar":
        room, day, start, end = slot(values)
        if db.execute(
            "SELECT 1 FROM connector_slots WHERE room=? AND day=? AND start<? AND end>?",
            (room, day, end, start),
        ).fetchone():
            raise Conflict("该时段已占用，请重新提交其他时段")
        db.execute(
            "INSERT INTO connector_slots VALUES(?,?,?,?,?)",
            (job, room, day, start, end),
        )
        return {
            "result": "已写入模拟日历",
            "room": room,
            "day": day,
            "start": start,
            "end": end,
        }
    if name in ("wecom", "feishu", "dingtalk"):
        message = {
            "wecom": {"msgtype": "text", "text": {"content": body}},
            "feishu": {"msg_type": "text", "content": {"text": body}},
            "dingtalk": {
                "msgtype": "markdown",
                "markdown": {"title": body.splitlines()[0], "text": body},
            },
        }
        return {"result": "已存入模拟收件箱，未外发", "message": message[name]}
    if name in ("erp", "crm", "mcp"):
        code = values[CATALOG[name]["fields"][0]]
        if name == "mcp":
            item = asyncio.run(asyncio.wait_for(catalog_call(code), timeout=12))
            if item.get("code") != code:
                raise RuntimeError("MCP result mismatch")
            if not item.get("name"):
                raise Conflict("未找到商品")
        else:
            item = CONFIG["stock" if name == "erp" else "clients"].get(code)
            if item is None:
                raise Conflict("样例中未找到该编码")
        return {"result": "查询成功", "code": code, "data": item}
    if name == "database":
        counts = db.execute(
            "SELECT (SELECT COUNT(*) FROM tickets),(SELECT COUNT(*) FROM notes)"
        ).fetchone()
        return {"result": "本部门累计数量", "tickets": counts[0], "notes": counts[1]}
    if name == "comfy":
        graph = deepcopy(CONFIG["workflow"])
        graph["2"]["inputs"]["text"] = values["提示词"]
        return {"result": "已存入模拟队列，未生成图片", "prompt": graph}
    raise Conflict("不支持的连接器")


def check_delivery(db, job, item):
    row = db.execute(
        """SELECT j.body,c.payload,j.action,p.scenario,u.owner FROM jobs j JOIN context c ON c.job=j.id
      JOIN plans p ON p.job=j.id JOIN custody u ON u.job=j.id JOIN tool_receipt r ON r.job=j.id AND r.name=j.action
      WHERE j.id=? AND j.status='done'""",
        (job,),
    ).fetchone()
    if not row:
        raise ValueError("本地动作尚未完成")
    body, payload, tool, scene, owner = row
    data = json.loads(payload)
    name = item["name"]
    values = data["connector_values"]
    if data["studio"]["connector"] != name or not available(db, name, values):
        raise ValueError("连接器已停用或绑定不一致")
    approval = governance.snapshot(db, job)
    access = tool_gateway.controls(db, tool)
    voters = {m for (m,) in db.execute("SELECT member FROM votes WHERE job=?", (job,))}
    roles = tool_gateway.roster()
    allowed = tool_gateway.policy(db, tool)["allowed"]
    if (
        approval["approved"] < approval["required"]
        or owner in voters
        or owner not in roles["submitter"]
        or not voters.issubset(roles["reviewer"])
        or (access["submitters"] is not None and owner not in access["submitters"])
        or (
            access["reviewers"] is not None and not voters.issubset(access["reviewers"])
        )
        or (allowed is not None and scene not in allowed)
        or db.execute("SELECT 1 FROM disabled WHERE name=?", (tool,)).fetchone()
    ):
        raise ValueError("审批或工具权限已变化")
    return body, values


def queue(db):
    rows = db.execute("""SELECT o.job FROM connector_outbox o
        LEFT JOIN connector_tasks t ON t.job=o.job ORDER BY coalesce(t.phase IN ('dead','paused'),0) DESC, o.state IN ('ready','retry') DESC, o.job DESC LIMIT 100""")
    return [{"job": job, **history(db, job)} for (job,) in rows]


def deliver(db, job, expected, outage=False):
    try:
        return attempt(db, job, expected, outage)
    except ValueError as exc:
        with db:
            governance.log(db, "connector_denied", job, reason=str(exc))
        raise


def attempt(db, job, expected, outage, lease=None):
    with db:
        db.execute("BEGIN IMMEDIATE")
        item = history(db, job)
        if not item:
            raise ValueError("找不到待投递记录")
        if item["state"] == "done":
            return item
        base = scheduler.guard(item["schedule"], lease)
        if (
            item["attempts"] != expected
            or expected - base >= 3
            or item["state"] not in ("ready", "retry")
        ):
            raise ValueError("记录已变化或重试已结束，请刷新核对")
        try:
            body, values = check_delivery(db, job, item)
        except ValueError as error:
            if lease is None:
                raise
            governance.log(db, "connector_denied", job, reason=str(error))
            scheduler.finish(db, job, "paused", 0)
            return history(db, job)
        name = item["name"]
        receipt = None
        db.execute("SAVEPOINT adapter")
        started = time.perf_counter()
        try:
            if outage:
                raise TimeoutError()
            result = invoke(db, job, name, body, values)
            receipt = json.dumps(result, ensure_ascii=False)
            state, detail = "done", result["result"]
        except Conflict as error:
            db.execute("ROLLBACK TO adapter")
            state, detail = "blocked", str(error)
        except Exception as exc:  # noqa: BLE001 -- isolate adapter failures and keep the attempt
            db.execute("ROLLBACK TO adapter")
            state = "retry" if expected - base < 2 else "failed"
            detail = "模拟超时" if outage else "调用失败 · " + type(exc).__name__
        db.execute("RELEASE adapter")
        db.execute(
            "UPDATE connector_outbox SET attempts=attempts+1,state=?,detail=?,receipt=? WHERE job=?",
            (state, detail, receipt, job),
        )
        governance.log(
            db,
            "connector_attempt",
            job,
            name=name,
            attempt=expected + 1,
            ms=round((time.perf_counter() - started) * 1000, 3),
            state=state,
            detail=detail,
        )
        if lease is not None:
            scheduler.finish(db, job, state, expected - base + 1)
    return history(db, job)
