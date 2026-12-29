import json
import os
import sqlite3
from launch import workflow
from contextlib import closing, contextmanager

from launch.pipeline import config, run, version


@contextmanager
def database():
    with closing(
        sqlite3.connect(os.getenv("LISTING_DB", "listings.db"), timeout=10)
    ) as db:
        db.row_factory = sqlite3.Row
        db.executescript("""
        CREATE TABLE IF NOT EXISTS previews(signature TEXT PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS workflows(id INTEGER PRIMARY KEY, plan TEXT NOT NULL, created DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS drafts(id INTEGER PRIMARY KEY, sku TEXT, request TEXT UNIQUE,
          payload TEXT, status TEXT, created DEFAULT CURRENT_TIMESTAMP);
        CREATE TABLE IF NOT EXISTS shelf(sku TEXT, channel TEXT, draft INTEGER UNIQUE,
          PRIMARY KEY(sku,channel));
        CREATE TABLE IF NOT EXISTS audit(draft INTEGER, actor TEXT, decision TEXT,
          created DEFAULT CURRENT_TIMESTAMP);
        """)
        with db:
            yield db


def read(db, job):
    row = db.execute("SELECT * FROM drafts WHERE id=?", (job,)).fetchone()
    if not row:
        raise ValueError("任务不存在")
    events = [
        dict(r)
        for r in db.execute("SELECT * FROM audit WHERE draft=? ORDER BY rowid", (job,))
    ]
    return dict(
        id=job, status=row["status"], events=events, **json.loads(row["payload"])
    )


def prepare(sku, key):
    with database() as db:
        old = db.execute("SELECT id,sku FROM drafts WHERE request=?", (key,)).fetchone()
        if old:
            if old["sku"] != sku:
                raise ValueError("请求编号冲突")
            return read(db, old["id"])
        active = workflow.history(db)[-1]
    proposal = run(config(), sku, active["plan"])
    proposal["revision"] = active["revision"]
    state = "blocked" if proposal["reason"] else "pending"
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        if workflow.history(db)[-1]["revision"] != proposal["revision"]:
            raise ValueError("生成期间流程已更新，请重试")
        cur = db.execute(
            "INSERT OR IGNORE INTO drafts(sku,request,payload,status) VALUES(?,?,?,?)",
            (sku, key, json.dumps(proposal), state),
        )
        if cur.rowcount:
            db.execute(
                "INSERT INTO audit(draft,actor,decision) VALUES(?,?,?)",
                (cur.lastrowid, "operator", state),
            )
        row = db.execute("SELECT id,sku FROM drafts WHERE request=?", (key,)).fetchone()
        if row["sku"] != sku:
            raise ValueError("请求编号冲突")
        return read(db, row["id"])


def review(job, approve):
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        draft = read(db, job)
        if draft["status"] != "pending":
            raise ValueError("任务已处理或被拦截")
        if approve:
            if draft.get("revision", 0) != workflow.history(db)[-1]["revision"]:
                raise ValueError("流程已变更，请重新生成提案")
            if draft["version"] != version(config()):
                raise ValueError("资料或规则已修改，请重新生成")
            try:
                db.execute(
                    "INSERT INTO shelf VALUES(?,?,?)",
                    (draft["sku"], draft["channel"], job),
                )
            except sqlite3.IntegrityError:
                raise ValueError("同一渠道已存在该商品")
        state = "listed" if approve else "rejected"
        db.execute("UPDATE drafts SET status=? WHERE id=?", (state, job))
        db.execute(
            "INSERT INTO audit(draft,actor,decision) VALUES(?,?,?)",
            (job, "reviewer", state),
        )
        return read(db, job)


def summary():
    with database() as db:
        rows = db.execute(
            "SELECT id,sku,status,created,json_extract(payload,'$.ms') AS ms,json_extract(payload,'$.estimate') AS estimate FROM drafts ORDER BY id DESC"
        )
        return [dict(r) for r in rows]
