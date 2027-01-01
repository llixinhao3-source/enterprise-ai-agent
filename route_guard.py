"""Workspace-local protection for task planning and review across API processes."""

import json
import math
import os
import time
from contextlib import contextmanager
from pathlib import Path

DEFAULTS = json.loads((Path(__file__).parent / "business/inference.json").read_text())
SCHEMA = """
CREATE TABLE IF NOT EXISTS route_health(
 stage TEXT,alias TEXT,generation INTEGER DEFAULT 0, failures INTEGER DEFAULT 0,
 resume REAL DEFAULT 0, probe REAL DEFAULT 0, blocked INTEGER DEFAULT 0,
 trips INTEGER DEFAULT 0, PRIMARY KEY(stage,alias));
CREATE TABLE IF NOT EXISTS route_window(stage TEXT,alias TEXT,started REAL);
CREATE INDEX IF NOT EXISTS recent_admissions ON route_window(stage,alias,started);
CREATE INDEX IF NOT EXISTS expired_admissions ON route_window(started);
"""


class Blocked(ValueError):
    def __init__(self, reason, seconds):
        self.retry_after = max(1, math.ceil(seconds))
        super().__init__(reason)


def policy():
    limits = {}
    for key, high in (
        ("requests_per_minute", 100000),
        ("failure_threshold", 100),
        ("cooldown_seconds", 3600),
        ("timeout_seconds", 90),
    ):
        value = os.getenv("INFERENCE_" + key.upper(), str(DEFAULTS[key]))
        if (
            not value.isascii()
            or not value.isdigit()
            or len(value) > 6
            or not 1 <= int(value) <= high
        ):
            raise ValueError("模型保护配置无效 " + key)
        limits[key] = int(value)
    return limits


def enter(database, key, rules):
    denied = None
    with database() as db, db:
        db.execute("BEGIN IMMEDIATE")
        now = time.time()
        db.execute("DELETE FROM route_window WHERE started<=?", (now - 60,))
        db.execute("INSERT OR IGNORE INTO route_health(stage,alias) VALUES(?,?)", key)
        generation, resume, probe = db.execute(
            "SELECT generation,resume,probe FROM route_health WHERE stage=? AND alias=?",
            key,
        ).fetchone()
        count, first = db.execute(
            "SELECT count(*),min(started) FROM route_window WHERE stage=? AND alias=?",
            key,
        ).fetchone()
        if max(resume, probe) > now:
            denied = Blocked("模型路由暂时熔断，请稍后再试", max(resume, probe) - now)
        elif count >= rules["requests_per_minute"]:
            denied = Blocked("模型路由每分钟请求已达上限", first + 60 - now)
        if denied:
            db.execute(
                "UPDATE route_health SET blocked=blocked+1 WHERE stage=? AND alias=?",
                key,
            )
        else:
            if resume:
                generation += 1
                db.execute(
                    "UPDATE route_health SET generation=?,probe=? WHERE stage=? AND alias=?",
                    (generation, now + 120, *key),
                )
            db.execute("INSERT INTO route_window VALUES(?,?,?)", (*key, now))
    if denied:
        raise denied
    return generation


def finish(database, key, generation, rules, outcome):
    with database() as db, db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT failures,probe FROM route_health WHERE stage=? AND alias=? AND generation=?",
            (*key, generation),
        ).fetchone()
        if not row:
            return
        failures, probe = row
        if outcome == "cancel":
            db.execute("UPDATE route_health SET probe=0 WHERE stage=? AND alias=?", key)
        elif outcome == "success":
            db.execute(
                "UPDATE route_health SET failures=0,resume=0,probe=0 WHERE stage=? AND alias=?",
                key,
            )
        elif probe or failures + 1 >= rules["failure_threshold"]:
            db.execute(
                """UPDATE route_health SET generation=generation+1,failures=failures+1,
                          trips=trips+1,resume=?,probe=0 WHERE stage=? AND alias=?""",
                (time.time() + rules["cooldown_seconds"], *key),
            )
        else:
            db.execute(
                "UPDATE route_health SET failures=failures+1 WHERE stage=? AND alias=?",
                key,
            )


@contextmanager
def protect(database, stage, alias):
    from model_gateway import ModelError

    rules = policy()
    key = (stage, alias)
    generation = enter(database, key, rules)
    outcome = "cancel"
    try:
        yield
        outcome = "success"
    except ModelError:
        outcome = "failure"
        raise
    finally:
        finish(database, key, generation, rules, outcome)


def snapshot(db):
    now = time.time()
    rows = []
    for stage, alias, failures, resume, probe, blocked, trips, count in db.execute(
        """
        SELECT h.stage,h.alias,h.failures,h.resume,h.probe,h.blocked,h.trips,
        (SELECT count(*) FROM route_window w WHERE w.stage=h.stage AND w.alias=h.alias AND w.started>?)
        FROM route_health h ORDER BY h.stage,h.alias""",
        (now - 60,),
    ):
        state = (
            "probe"
            if probe > now
            else "open"
            if resume > now
            else "ready"
            if resume
            else "closed"
        )
        rows.append(
            {
                "stage": stage,
                "alias": alias,
                "state": state,
                "failures": failures,
                "retry_after": max(0, math.ceil(max(resume, probe) - now)),
                "blocked": blocked,
                "trips": trips,
                "last_minute": count,
            }
        )
    return {"policy": policy(), "routes": rows}
