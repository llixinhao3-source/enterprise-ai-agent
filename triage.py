"""Versioned departmental routing policy for smart drafts."""

import json
import os
from pathlib import Path

import governance
import strategy

DEFAULTS = json.loads((Path(__file__).parent / "business/triage.json").read_text())
SCHEMA = """
CREATE TABLE IF NOT EXISTS phrase_reports(id INTEGER PRIMARY KEY,job INTEGER,label TEXT);
CREATE INDEX IF NOT EXISTS phrase_jobs ON phrase_reports(job,id);
CREATE TABLE IF NOT EXISTS phrase_reviews(token TEXT PRIMARY KEY,member TEXT);
CREATE TABLE IF NOT EXISTS phrase_versions(scene TEXT,rev INTEGER,body TEXT,previous TEXT,action TEXT,token TEXT,PRIMARY KEY(scene,rev));
CREATE TABLE IF NOT EXISTS routing(scenario TEXT, revision INTEGER, body TEXT, PRIMARY KEY(scenario,revision));
CREATE TABLE IF NOT EXISTS followups(job INTEGER PRIMARY KEY, question TEXT);
"""


def current(db, scenario):
    row = db.execute(
        "SELECT revision,body FROM routing WHERE scenario=? ORDER BY revision DESC LIMIT 1",
        (scenario,),
    ).fetchone()
    if row:
        return {"revision": row[0], **json.loads(row[1])}
    return {
        "revision": 0,
        "enabled": (
            os.getenv("AGENT_RULES_FIRST") == "1"
            and not os.getenv("AGENT_VERIFIER", "").strip()
        ),
        "complex": False,
        "direct": DEFAULTS["direct"].get(scenario, []),
        "pause": [],
    }


def candidate(enabled, direct, pause, complex=False):
    def terms(words):
        clean = list(dict.fromkeys(w.strip() for w in words))
        if len(clean) > 20 or any(not s or len(s) > 24 for s in clean):
            raise ValueError("每组最多 20 项，每项 1 至 24 字")
        return clean

    body = {
        "complex": complex,
        "enabled": enabled,
        "direct": terms(direct),
        "pause": terms(pause),
    }
    if set(body["direct"]) & set(body["pause"]):
        raise ValueError("同一词不能同时用于直接送审与暂停")
    return body


def save(db, scenario, expected, enabled, direct, pause, complex=False):
    body = candidate(enabled, direct, pause, complex)
    with db:
        db.execute("BEGIN IMMEDIATE")
        if current(db, scenario)["revision"] != expected:
            raise ValueError("规则版本已变化，请重新加载后再保存")
        report = strategy.replay(
            scenario, current(db, scenario), {**body, "revision": expected + 1}
        )
        if not report["passed"]:
            failed = [r["text"] for r in report["rows"] if not r["passed"]]
            failed.extend(r["text"] for r in report["losses"])
            raise ValueError("分流回归未通过，原版本保持不变 · " + failed[0])
        db.execute(
            "INSERT INTO routing VALUES(?,?,?)",
            (scenario, expected + 1, json.dumps(body)),
        )
        governance.log(db, "routing_saved", scenario=scenario, revision=expected + 1)
    return current(db, scenario)


def route(config, text, intent, allowed):
    if not config["enabled"]:
        config = {**config, "direct": [], "pause": [], "complex": False}
    return classify(config, text, intent, allowed)


def classify(config, text, intent, allowed):
    def match(terms):
        return next((w for w in terms if w in text), None)

    def result(path, level, reason):
        return {
            "revision": config["revision"],
            "path": path,
            "level": level,
            "reason": reason,
        }

    stop = match(config["pause"] + DEFAULTS["consult"] + DEFAULTS["cancel"])
    if stop or intent["intent"] == "pause":
        return result("stop", "low", "暂停办理" + (" · " + stop if stop else ""))
    if intent["intent"] == "ask":
        return result("ask", "low", intent["question"])
    if not allowed:
        return result("stop", "low", "前置复核未通过")
    if strategy.risk(text):
        return result("review", "low", "敏感请求仅拟定已注册动作，须具名会签")
    if match(DEFAULTS["uncertain"]):
        return result("manual", "low", "意图存在不确定表述，请复核人确认")
    if config.get("complex") and intent["extras"]:
        return result("model", "medium", "多步骤请求交模型核对")
    direct = next(
        (
            word
            for word in config["direct"]
            if text.lstrip().startswith(word)
            or any(prefix + word in text for prefix in DEFAULTS["request_prefix"])
        ),
        None,
    )
    # Only the model fallback checks the scoped text. All vetoes see the original.
    signals = text
    span = intent.get("description_span")
    if span:
        signals = text[:span[0]] + " " + text[span[1]:]
    if direct and not any(word in signals for word in DEFAULTS["model_if"]):
        reason = "明确办理词 · " + direct
        if span:
            reason += " · 否定词仅描述字段内容"
        return result("rules", "high", reason)
    return result("model", "medium", "需规划模型核对")


def refer(db, job, question):
    with db:
        db.execute("BEGIN IMMEDIATE")
        governance.independent(governance.snapshot(db, job))
        row = db.execute(
            "SELECT j.status,c.payload FROM jobs j JOIN context c ON c.job=j.id WHERE j.id=?",
            (job,),
        ).fetchone()
        if (
            not row
            or row[0] != "held"
            or (json.loads(row[1]).get("routing") or {}).get("path") != "manual"
            or not question.strip()
        ):
            raise ValueError("请选择待人工核实的任务并填写问题")
        if db.execute("SELECT 1 FROM followups WHERE job=?", (job,)).fetchone():
            raise ValueError("已发起追问，请刷新")
        db.execute("INSERT INTO followups VALUES(?,?)", (job, question.strip()))
        governance.log(db, "clarification_requested", job)


def inbox(db, actor, before):
    """Only show actionable open leaves in this identity mode."""
    member = governance.owner()
    rows = db.execute(
        """
    SELECT j.id,p.scenario,
      CASE WHEN f.job IS NULL AND json_extract(c.payload,'$.routing.path')='manual'
      THEN 'review' ELSE 'answer' END AS purpose
    FROM jobs j JOIN context c ON c.job=j.id JOIN custody u ON u.job=j.id
    JOIN plans p ON p.job=j.id LEFT JOIN followups f ON f.job=j.id
    WHERE j.status='held' AND (? IS NULL OR j.id<?)
    AND json_extract(c.payload,'$.routing.path') IN ('ask','manual')
    AND json_extract(c.payload,'$.resolution') IS NULL
    AND NOT EXISTS (SELECT 1 FROM context child WHERE json_extract(child.payload,'$.parent')=j.id)
    AND (u.owner='')=(?='')
    AND ((purpose='review' AND ? IN ('demo','reviewer') AND (?='' OR u.owner!=?))
      OR (purpose='answer' AND ? IN ('demo','submitter') AND u.owner=?))
    ORDER BY j.id DESC LIMIT 21
    """,
        (before, before, member, actor, member, member, actor, member),
    ).fetchall()
    return {"items": rows[:20], "before": rows[19][0] if len(rows) > 20 else None}
