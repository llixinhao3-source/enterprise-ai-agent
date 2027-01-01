"""Per-department storage, immutable workflow versions and bounded history."""

import json
import os
import re
from contextvars import ContextVar
from pathlib import Path

import budget
import governance
import model_gateway
import model_policy
import quality
import tool_gateway
import triage

scope = ContextVar("department", default="")
SCHEMA = (
    tool_gateway.SCHEMA
    + model_policy.SCHEMA
    + model_gateway.SCHEMA
    + quality.SCHEMA
    + triage.SCHEMA
    + governance.SCHEMA
    + budget.SCHEMA
    + """
CREATE TABLE IF NOT EXISTS registered_agents(
 scene TEXT PRIMARY KEY, name TEXT NOT NULL, revision INTEGER NOT NULL,
 generation INTEGER NOT NULL, enabled INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS intake_receipts(owner TEXT, token TEXT, signature TEXT, jobs TEXT, PRIMARY KEY(owner,token));
CREATE TABLE IF NOT EXISTS diagnoses(job INTEGER PRIMARY KEY,revision INTEGER,cause TEXT,feedback INTEGER,status TEXT);
CREATE TABLE IF NOT EXISTS regression_cases(job INTEGER PRIMARY KEY,scene TEXT,revision INTEGER,body TEXT,expected TEXT);
CREATE TABLE IF NOT EXISTS experiment_head(scene TEXT PRIMARY KEY,batch TEXT);
CREATE TABLE IF NOT EXISTS experiments(id INTEGER PRIMARY KEY,scene TEXT,body TEXT,at TEXT DEFAULT CURRENT_TIMESTAMP);
CREATE TABLE IF NOT EXISTS planner_releases(scene TEXT,revision INTEGER,body TEXT,at TEXT DEFAULT CURRENT_TIMESTAMP,PRIMARY KEY(scene,revision));
CREATE TABLE IF NOT EXISTS trials(id INTEGER PRIMARY KEY,scene TEXT,run INTEGER,percent INTEGER,body TEXT,state TEXT,reason TEXT,at TEXT DEFAULT CURRENT_TIMESTAMP,ended TEXT);
CREATE UNIQUE INDEX IF NOT EXISTS one_active_trial ON trials(scene) WHERE state='active';
CREATE TABLE IF NOT EXISTS comparisons(id INTEGER PRIMARY KEY,trial INTEGER,job INTEGER UNIQUE,pair TEXT,served INTEGER,expected TEXT);
CREATE INDEX IF NOT EXISTS trial_samples ON comparisons(trial,id);
CREATE TABLE IF NOT EXISTS paired_time(job INTEGER,revision INTEGER,manual INTEGER,assisted INTEGER,PRIMARY KEY(job,revision));
CREATE TABLE IF NOT EXISTS employee_feedback(job INTEGER,revision INTEGER,resolved INTEGER,minutes INTEGER,note TEXT,at REAL,PRIMARY KEY(job,revision));
"""
    + """
CREATE TABLE IF NOT EXISTS versions(scenario TEXT, revision INTEGER, config TEXT, restored INTEGER, PRIMARY KEY(scenario,revision));
CREATE TABLE IF NOT EXISTS messages(job INTEGER PRIMARY KEY, scenario TEXT, thread TEXT);
CREATE INDEX IF NOT EXISTS conversation ON messages(scenario,thread,job);
CREATE TABLE IF NOT EXISTS receipts(request TEXT PRIMARY KEY,job INTEGER UNIQUE);
"""
)


def path():
    base = Path(os.getenv("TASK_DB", "tasks.db"))
    if not scope.get():
        return str(base)
    if not re.fullmatch(r"[a-z0-9_-]{1,40}\.[a-z0-9_-]{1,40}", scope.get()):
        raise ValueError("工作空间无效")
    return str(base.with_name(base.name + "." + scope.get() + ".db"))


def versions(db, scenario):
    return [
        {"revision": n, "config": json.loads(c), "restored": r}
        for n, c, r in db.execute(
            "SELECT revision,config,restored FROM versions WHERE scenario=? ORDER BY revision DESC",
            (scenario,),
        )
    ]


def get(db, scenario, revision):
    row = db.execute(
        "SELECT config FROM versions WHERE scenario=? AND revision=?",
        (scenario, revision),
    ).fetchone()
    if not row:
        raise ValueError("找不到指定版本")
    return json.loads(row[0])


def save(db, scenario, expected, config=None, restore=None):
    with db:
        db.execute("BEGIN IMMEDIATE")
        return save_locked(db, scenario, expected, config, restore)


def save_locked(db, scenario, expected, config, restore=None):
    if not db.in_transaction:
        raise RuntimeError("Version save requires a transaction")
    current = db.execute(
        "SELECT coalesce(max(revision),0) FROM versions WHERE scenario=?",
        (scenario,),
    ).fetchone()[0]
    if current != expected:
        raise ValueError("版本已变化，请刷新后再保存")
    if restore is not None:
        config = get(db, scenario, restore)
    db.execute(
        "INSERT INTO versions VALUES(?,?,?,?)",
        (scenario, current + 1, json.dumps(config), restore),
    )
    governance.log(
        db,
        "version_saved",
        scenario=scenario,
        revision=current + 1,
        restored=restore,
    )
    return current + 1


def recent(db, scenario, thread):
    if not thread:
        return []
    if not re.fullmatch(r"[\w-]{1,48}", thread):
        raise ValueError("会话编号仅允许字母、数字、汉字、下划线和短横线")
    rows = db.execute(
        """SELECT j.id,substr(j.body,1,240) FROM messages m JOIN jobs j ON j.id=m.job
    WHERE m.scenario=? AND m.thread=? AND j.status='done'
    AND (?='' OR j.id IN (SELECT job FROM custody WHERE owner=?)) ORDER BY j.id DESC LIMIT 3""",
        (scenario, thread, governance.owner(), governance.owner()),
    )
    return [{"job": n, "text": t} for n, t in rows][::-1]
