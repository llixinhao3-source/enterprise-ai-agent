"""Department-local production, with an independent review of each asset request."""

import hashlib
import json
import os
import time
import uuid
from pathlib import Path

import file_tools
import governance
import media_probe
import model_policy

RULES = json.loads((Path(__file__).parent / "business/production.json").read_text())
SCHEMA = """
CREATE TABLE IF NOT EXISTS productions(
 id TEXT PRIMARY KEY,job INTEGER,goal TEXT,engine TEXT,template INTEGER,caption TEXT,
 digest TEXT,size INTEGER,price INTEGER,state TEXT,attempt INTEGER DEFAULT 0,
 updated REAL,source BLOB,artifact BLOB,prompt TEXT,completed INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS production_feedback(id TEXT PRIMARY KEY,adopted INTEGER);
CREATE INDEX IF NOT EXISTS production_job ON productions(job);
CREATE INDEX IF NOT EXISTS production_queue ON productions(state,updated);
"""


def options(scene):
    enabled = set(os.getenv("PRODUCTION_GOALS", "").split(","))
    return {k: v for k, v in RULES.items() if k in enabled and scene in v["scenes"]}


def catalog(db, job):
    info = governance.snapshot(db, job)
    if not info["compatible"]:
        raise ValueError("身份模式已变化")
    row = db.execute(
        "SELECT scenario FROM plans JOIN jobs ON jobs.id=plans.job WHERE job=? AND status='done'",
        (job,),
    ).fetchone()
    if not row:
        raise ValueError("请先完成原单")
    cursor = db.execute(
        "SELECT id,goal,engine,caption,digest,size,state,attempt,price,adopted FROM productions LEFT JOIN production_feedback USING(id) WHERE job=? ORDER BY productions.rowid DESC",
        (job,),
    )
    return {
        "options": options(row[0]),
        "items": [
            dict(zip([c[0] for c in cursor.description], r, strict=True))
            for r in cursor
        ],
    }


def request(db, job, goal, digest, size, caption):
    with db:
        db.execute("BEGIN IMMEDIATE")
        scene = file_tools.context(db, job)
        rule = options(scene).get(goal)
        if not rule:
            raise ValueError("该业务未开放此目标")
        caption = caption.strip()
        if rule["engine"] == "studio":
            lines = caption.split("\n")
            if len(lines) > 3 or any(not x.strip() or len(x) > 14 for x in lines):
                raise ValueError("请填写 1 至 3 行文案，每行最多 14 字")
        elif caption:
            raise ValueError("图片校正无需文案")
        if (
            db.execute(
                "SELECT count(*) FROM productions WHERE job=?", (job,)
            ).fetchone()[0]
            >= 20
        ):
            raise ValueError("每单最多 20 项制作申请")
        if db.execute(
            "SELECT 1 FROM productions WHERE job=? AND goal=? AND digest=? AND caption=? AND state NOT IN ('rejected','failed','deleted')",
            (job, goal, digest, caption),
        ).fetchone():
            raise ValueError("相同制作申请已存在")
        key = uuid.uuid4().hex
        db.execute(
            "INSERT INTO productions(id,job,goal,engine,template,caption,digest,size,price,state,updated) VALUES(?,?,?,?,?,?,?,?,?,'pending',?)",
            (
                key,
                job,
                goal,
                rule["engine"],
                rule.get("templates", {}).get(scene),
                caption,
                digest,
                size,
                rule["estimate_fen"],
                time.time(),
            ),
        )
        governance.log(
            db, "production_requested", job, production=key, goal=goal, digest=digest
        )
    return {"id": key}


def change(db, job, key, action, data=None):
    with db:
        db.execute("BEGIN IMMEDIATE")
        scene = file_tools.context(db, job, review=action in ("approve", "reject"))
        row = db.execute(
            "SELECT state,digest,size,goal,engine,template,price FROM productions WHERE job=? AND id=?",
            (job, key),
        ).fetchone()
        if not row:
            raise ValueError("未找到制作记录")
        state, digest, size, goal, engine, template, price = row
        raw = None
        if action == "delete" and state in (
            "done",
            "failed",
            "approved",
            "pending",
            "queued",
            "uncertain",
        ):
            target = "deleted"
        elif action == "reject" and state == "pending":
            target = "rejected"
        else:
            rule = options(scene).get(goal)
            if not rule or (engine, template, price) != (
                rule["engine"],
                rule.get("templates", {}).get(scene),
                rule["estimate_fen"],
            ):
                raise ValueError("业务策略已变化，请重新申请")
            if state == "pending" and action == "approve":
                target = "approved"
            elif state == "approved" and action == "submit":
                raw, fmt = media_probe.decode(data, False)
                if (
                    fmt != "png_pipe"
                    or len(raw) != size
                    or hashlib.sha256(raw).hexdigest() != digest
                ):
                    raise ValueError("请选择审批时的同一张 PNG")
                if raw[12:16] != b"IHDR" or not all(
                    0 < int.from_bytes(raw[i : i + 4], "big") <= 1024 for i in (16, 20)
                ):
                    raise ValueError("图片宽高各不超过 1024 像素")
                target = "queued"
            else:
                raise ValueError("状态已变化，请刷新")
        db.execute(
            "UPDATE productions SET state=?,updated=?,source=?,artifact=NULL WHERE id=?",
            (target, time.time(), raw, key),
        )
        governance.log(db, "production_" + target, job, production=key)
    return {"state": target}


def feedback(db, job, key, adopted):
    with db:
        db.execute("BEGIN IMMEDIATE")
        file_tools.context(db, job)
        if not db.execute(
            "SELECT 1 FROM productions WHERE job=? AND id=? AND state='done'",
            (job, key),
        ).fetchone():
            raise ValueError("请先完成制作")
        db.execute(
            "INSERT OR REPLACE INTO production_feedback VALUES(?,?)",
            (key, int(adopted)),
        )
        governance.log(db, "production_feedback", job, production=key, adopted=adopted)
    return {"adopted": adopted}


def summary(db):
    return {"text": model_policy.metrics(db), "media": media_metrics(db)}


def media_metrics(db):
    rows = db.execute(
        """SELECT engine,count(*),sum(artifact IS NOT NULL),sum(attempt),sum(completed),sum(completed*coalesce(price,0)),sum(completed*(price IS NULL)),sum(adopted IS 1),sum(adopted IS 0) FROM productions LEFT JOIN production_feedback USING(id) GROUP BY engine"""
    )
    return [
        dict(
            zip(
                (
                    "engine",
                    "requests",
                    "available",
                    "attempts",
                    "completed",
                    "estimated_fen",
                    "unpriced",
                    "adopted",
                    "rework",
                ),
                r,
                strict=True,
            )
        )
        for r in rows
    ]
