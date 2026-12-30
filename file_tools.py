"""Approved, read-only file checks. Never persist the original file."""

import asyncio
import hashlib
import json
import sys
import time
import uuid
from pathlib import Path

import governance
import media_probe

ROOT = Path(__file__).resolve().parent
RULES = json.loads((ROOT / "business/file_tools.json").read_text())
FIELDS = {
    "text_metrics": {"lines", "characters", "bytes"},
    "csv_quality": {"rows", "columns", "empty_cells"},
}
MEDIA = {"image_check", "video_check"}
for tool in MEDIA:
    FIELDS[tool] = {"samples", "brightness", "dark_samples", "change"}
SCHEMA = """
CREATE TABLE IF NOT EXISTS file_registry(name TEXT PRIMARY KEY,revision INTEGER,scopes TEXT,signature TEXT);
CREATE TABLE IF NOT EXISTS file_checks(
 id TEXT PRIMARY KEY,job INTEGER,name TEXT,revision INTEGER,digest TEXT,size INTEGER,
 state TEXT,expires REAL,output TEXT);
CREATE INDEX IF NOT EXISTS file_job ON file_checks(job);
"""


class Unavailable(ValueError):
    pass


def signature(tool):
    h = hashlib.sha256(json.dumps(tool.inputSchema, sort_keys=True).encode())
    for filename in (
        "file_provider.py",
        "csv_check.py",
        "media_probe.py",
        "business/file_tools.json",
    ):
        h.update((ROOT / filename).read_bytes())
    return h.hexdigest()


async def exchange(name=None, expected=None, text=None):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    params = StdioServerParameters(
        command=sys.executable, args=[str(ROOT / "file_provider.py")]
    )
    async with (
        asyncio.timeout(20),
        stdio_client(params) as streams,
        ClientSession(*streams) as client,
    ):
        await client.initialize()
        found = {
            tool.name: signature(tool)
            for tool in (await client.list_tools()).tools
            if tool.name in RULES and tool.name in FIELDS
        }
        if name is None:
            return found
        if found.get(name) != expected:
            return None
        response = await client.call_tool(name, {"text": text})
        if response.isError:
            return None
        return json.loads(response.content[0].text)


def contact(*args):
    try:
        return asyncio.run(exchange(*args))
    except Exception as exc:
        raise Unavailable("MCP 进程未能完成请求") from exc


def policy(db, name):
    if name not in RULES:
        raise ValueError("工具未登记")
    row = db.execute(
        "SELECT revision,scopes,signature FROM file_registry WHERE name=?", (name,)
    ).fetchone()
    return (row[0], json.loads(row[1]), row[2]) if row else (0, [], "")


def catalog(db, discover=False):
    found = contact() if discover else None
    items = []
    for name, rule in RULES.items():
        rev, scopes, sig = policy(db, name)
        if found is None and not scopes:
            continue
        items.append(
            {
                **rule,
                "name": name,
                "revision": rev,
                "allowed": scopes,
                "detected": None if found is None else name in found,
                "changed": bool(
                    found is not None and scopes and sig != found.get(name)
                ),
            }
        )
    return items


def register(db, name, expected, scopes):
    if (
        name not in RULES
        or len(set(scopes)) != len(scopes)
        or not set(scopes) <= set(RULES[name]["scenarios"])
    ):
        raise ValueError("未登记工具或场景")
    sig = contact().get(name) if scopes else ""
    if scopes and not sig:
        raise Unavailable("MCP 未发现该工具")
    with db:
        db.execute("BEGIN IMMEDIATE")
        if policy(db, name)[0] != expected:
            raise ValueError("策略版本已变化")
        db.execute(
            "INSERT OR REPLACE INTO file_registry VALUES(?,?,?,?)",
            (name, expected + 1, json.dumps(scopes), sig),
        )
        governance.log(
            db, "file_policy", tool=name, revision=expected + 1, allowed=scopes
        )
    return {"revision": expected + 1}


def context(db, job, review=False):
    info = governance.snapshot(db, job)
    if review:
        governance.independent(info)
    elif not info["compatible"] or governance.owner() != info["owner"]:
        raise ValueError("仅原提交人可操作")
    row = db.execute(
        "SELECT scenario FROM plans JOIN jobs ON jobs.id=plans.job WHERE jobs.id=? AND status='done'",
        (job,),
    ).fetchone()
    if not row:
        raise ValueError("请先完成原单")
    return row[0]


def digest(text):
    data = text.encode()
    if not 0 < len(data) <= 65536 or "\0" in text:
        raise ValueError("仅支持非空 UTF-8 文件，最大 64 KiB")
    return hashlib.sha256(data).hexdigest(), len(data)


def history(db, job):
    cur = db.execute(
        "SELECT id,name,revision,digest,size,state,expires,output FROM file_checks WHERE job=? ORDER BY rowid DESC LIMIT 20",
        (job,),
    )
    items = []
    for row in cur:
        item = dict(zip([c[0] for c in cur.description], row, strict=True))
        if item["expires"] <= time.time() and item["state"] in (
            "pending",
            "approved",
            "running",
        ):
            item["state"] = "expired"
        if item["output"]:
            item["output"] = json.loads(item["output"])
        items.append(item)
    return items


def request(db, job, name, fingerprint, size):
    with db:
        db.execute("BEGIN IMMEDIATE")
        scenario = context(db, job)
        rev, scopes, _ = policy(db, name)
        if scenario not in scopes:
            raise ValueError("此场景未启用该工具")
        key = uuid.uuid4().hex
        db.execute(
            "INSERT INTO file_checks VALUES(?,?,?,?,?,?,'pending',?,NULL)",
            (key, job, name, rev, fingerprint, size, time.time() + 600),
        )
        governance.log(
            db, "file_requested", job, tool=name, request=key, revision=rev, size=size
        )
        return {"id": key}


def guard(db, job, key, state, review=False):
    scenario = context(db, job, review)
    row = db.execute(
        "SELECT name,revision,digest,size FROM file_checks WHERE job=? AND id=? AND state=? AND expires>?",
        (job, key, state, time.time()),
    ).fetchone()
    if not row:
        raise ValueError("请求已失效或已处理")
    name, rev, fingerprint, size = row
    current, scopes, sig = policy(db, name)
    if current != rev or scenario not in scopes:
        raise ValueError("权限已变化，请重新申请")
    return name, (fingerprint, size), sig


def mark(db, job, key, state, output=None):
    db.execute(
        "UPDATE file_checks SET state=?,output=? WHERE id=? AND job=?",
        (state, json.dumps(output) if output else None, key, job),
    )
    governance.log(db, "file_" + state, job, request=key)


def review(db, job, key, approved):
    with db:
        db.execute("BEGIN IMMEDIATE")
        guard(db, job, key, "pending", True)
        mark(db, job, key, "approved" if approved else "rejected")


def run(db, job, key, text):
    with db:
        db.execute("BEGIN IMMEDIATE")
        name, fingerprint, sig = guard(db, job, key, "approved")
        if name in MEDIA:
            raw, _ = media_probe.decode(text, name == "video_check")
            actual = (hashlib.sha256(raw).hexdigest(), len(raw))
        else:
            actual = digest(text)
        if actual != fingerprint:
            raise ValueError("文件与审批时不一致")
        mark(db, job, key, "running")
    try:
        output = contact(name, sig, text)
        if (
            not isinstance(output, dict)
            or set(output) != FIELDS[name]
            or any(type(v) is not int or not 0 <= v <= 65536 for v in output.values())
        ):
            raise Unavailable("工具执行失败，请检查文件及运行环境后重新申请")
        with db:
            db.execute("BEGIN IMMEDIATE")
            guard(db, job, key, "running")
            mark(db, job, key, "done", output)
        return output
    except Exception:
        with db:
            db.execute("BEGIN IMMEDIATE")
            mark(db, job, key, "failed")
        raise
