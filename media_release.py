"""Replay and release controls scoped to the current department database."""

import hashlib
import json
import os
import time
from contextlib import nullcontext
from pathlib import Path

import governance
import media_planning as planner
import media_replay
import model_gateway

CONFIG = planner.RELEASE
SCHEMA = """
CREATE TABLE IF NOT EXISTS replay_cases(id INTEGER PRIMARY KEY,job INTEGER,source TEXT,kind TEXT,actual TEXT,brief TEXT,suggestion TEXT,expected TEXT,UNIQUE(source,kind));
CREATE TABLE IF NOT EXISTS replay_runs(id INTEGER PRIMARY KEY,created REAL,signature TEXT,report TEXT);
CREATE TABLE IF NOT EXISTS media_versions(id INTEGER PRIMARY KEY,percent INTEGER,run INTEGER,reason TEXT,created REAL);
CREATE TABLE IF NOT EXISTS media_incidents(version INTEGER,job INTEGER,PRIMARY KEY(version,job));
CREATE TABLE IF NOT EXISTS media_origins(id TEXT PRIMARY KEY,choice TEXT,version INTEGER);
"""


def add(db, job, source, kind, actual, text="", suggestion=""):
    db.execute(
        "INSERT OR IGNORE INTO replay_cases(job,source,kind,actual,brief,suggestion) VALUES(?,?,?,?,?,?)",
        (job, source, kind, actual, text, suggestion),
    )


def flag(db, job, key, kind):
    row = db.execute(
        "SELECT coalesce(choice,goal) FROM productions LEFT JOIN media_origins USING(id) WHERE id=? AND job=?",
        (key, job),
    ).fetchone()
    if row:
        add(db, job, key, kind, row[0])


def review(db, key, text, expected):
    text = text.strip()
    with db:
        db.execute("BEGIN IMMEDIATE")
        if expected == "dismiss":
            changed = db.execute("DELETE FROM replay_cases WHERE id=?", (key,))
        else:
            if not text or expected not in planner.POLICY["choices"]:
                raise ValueError("请提供已脱敏的回归题和正确动作")
            if db.execute(
                "SELECT 1 FROM replay_cases WHERE brief=? AND expected IS NOT NULL AND id!=?",
                (text, key),
            ).fetchone():
                raise ValueError("该题已收录")
            changed = db.execute(
                "UPDATE replay_cases SET brief=?,expected=? WHERE id=?",
                (text, expected, key),
            )
        if not changed.rowcount:
            raise ValueError("未找到记录")
        governance.log(db, "media_case_review", case=key, expected=expected)
    return {"saved": True}


def corpus(db):
    return media_replay.fixtures() + [
        ["部门", text, expected]
        for text, expected in db.execute(
            "SELECT brief,expected FROM replay_cases WHERE expected IS NOT NULL ORDER BY id"
        )
    ]


def signature(cases):
    config = [
        CONFIG,
        planner.POLICY,
        planner.INTAKE,
        cases,
        os.getenv("MEDIA_MODEL", ""),
        os.getenv("MODEL_ROUTES", ""),
    ]
    h = hashlib.sha256(json.dumps(config, sort_keys=True).encode())
    for module in (planner, media_replay, model_gateway):
        h.update(Path(module.__file__).read_bytes())
    return h.hexdigest()


def latest(db):
    return db.execute(
        "SELECT id,percent,run FROM media_versions ORDER BY id DESC LIMIT 1"
    ).fetchone() or (0, 0, None)


def route(db, job):
    version, percent, run = latest(db)
    bucket = int(hashlib.sha256(str(job).encode()).hexdigest()[:8], 16) % 100
    candidate = bucket < percent
    if candidate:
        saved = db.execute(
            "SELECT signature FROM replay_runs WHERE id=?", (run,)
        ).fetchone()
        candidate = bool(saved and saved[0] == signature(corpus(db)))
    return version, candidate


def record(db, percent, run, reason):
    cursor = db.execute(
        "INSERT INTO media_versions(percent,run,reason,created) VALUES(?,?,?,?)",
        (percent, run, reason, time.time()),
    )
    governance.log(
        db,
        "media_release",
        version=cursor.lastrowid,
        percent=percent,
        report=run,
        reason=reason,
    )
    return {"version": cursor.lastrowid, "percent": percent}


def incident(db, version, job):
    with db:
        db.execute("BEGIN IMMEDIATE")
        if latest(db)[0] != version:
            return
        db.execute("INSERT OR IGNORE INTO media_incidents VALUES(?,?)", (version, job))
        count = db.execute(
            "SELECT count(*) FROM media_incidents WHERE version=?", (version,)
        ).fetchone()[0]
        if count >= CONFIG["rollback_errors"]:
            record(db, 0, None, "automatic")


def replay(db):
    cases = corpus(db)
    stamp = signature(cases)
    with model_gateway.admission(lambda: nullcontext(db), "media_replay"):
        report = media_replay.compare(cases, os.getenv("MEDIA_MODEL", ""))
    with db:
        db.execute("BEGIN IMMEDIATE")
        if signature(corpus(db)) != stamp:
            raise ValueError("题库或策略已更新，请重新回放")
        run = db.execute(
            "INSERT INTO replay_runs(created,signature,report) VALUES(?,?,?)",
            (time.time(), stamp, json.dumps(report)),
        ).lastrowid
        governance.log(db, "media_replayed", report=run, allowed=report["allowed"])
    return {"id": run, **report}


def rollout(db, expected, percent, run=None):
    with db:
        db.execute("BEGIN IMMEDIATE")
        version, old, _ = latest(db)
        if expected != version:
            raise ValueError("发布版本已变化，请刷新")
        if percent == 0:
            if old == 0:
                raise ValueError("当前已经是稳定版")
            return record(db, 0, None, "manual")
        if percent not in CONFIG["percentages"]:
            raise ValueError("不支持该比例")
        row = db.execute(
            "SELECT id,created,signature,report FROM replay_runs ORDER BY id DESC LIMIT 1"
        ).fetchone()
        if (
            not row
            or row[0] != run
            or row[1] < time.time() - 3600 * CONFIG["report_hours"]
            or row[2] != signature(corpus(db))
            or not json.loads(row[3])["allowed"]
        ):
            raise ValueError("请先通过最新题库的回放")
        previous = latest(db)[2]
        if old and previous != run:
            active = db.execute(
                "SELECT signature FROM replay_runs WHERE id=?", (previous,)
            ).fetchone()
            if not active or active[0] != row[2]:
                old = 0
        if old == 0 and percent > CONFIG["percentages"][0]:
            raise ValueError("请从最小比例开始灰度")
        if db.execute(
            "SELECT 1 FROM media_versions WHERE reason='automatic' AND created>=?",
            (row[1],),
        ).fetchone():
            raise ValueError("自动回滚后需要重新回放")
        return record(db, percent, run, "rollout")


def status(db):
    version, percent, run = latest(db)
    row = db.execute(
        "SELECT id,created,signature,report FROM replay_runs ORDER BY id DESC LIMIT 1"
    ).fetchone()
    stamp = signature(corpus(db))
    valid = bool(
        row
        and row[2] == stamp
        and row[1] >= time.time() - 3600 * CONFIG["report_hours"]
    )
    active = bool(
        percent
        and db.execute(
            "SELECT 1 FROM replay_runs WHERE id=? AND signature=?", (run, stamp)
        ).fetchone()
    )
    if (
        row
        and db.execute(
            "SELECT 1 FROM media_versions WHERE reason='automatic' AND created>=?",
            (row[1],),
        ).fetchone()
    ):
        valid = False
    rows = db.execute(
        "SELECT id,job,kind,actual,brief,suggestion,expected FROM replay_cases ORDER BY expected IS NOT NULL,id DESC LIMIT 50"
    )
    return {
        "version": version,
        "percent": percent,
        "effective": percent if active else 0,
        "run": run,
        "valid": valid,
        "report": {"id": row[0], **json.loads(row[3])} if row else None,
        "cases": [
            dict(
                zip(
                    ("id", "job", "kind", "actual", "brief", "suggestion", "expected"),
                    r,
                    strict=True,
                )
            )
            for r in rows
        ],
        "choices": planner.POLICY["choices"],
        "percentages": CONFIG["percentages"],
        "history": list(
            db.execute(
                "SELECT id,percent,run,reason FROM media_versions ORDER BY id DESC LIMIT 10"
            )
        ),
    }
