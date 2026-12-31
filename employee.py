"""Explicit, reviewable intake. Preview creates no jobs and never executes tools."""

import hashlib
import json
import time
from pathlib import Path

import decisions
import governance
import planning
import runtime
import service
import triage
import workflows
import workspace

RULES = json.loads((Path(__file__).parent / "business/intake.json").read_text())


def matches(text, words):
    return any(w in text for w in words)


def identify(text):
    return [k for k, terms in RULES["signals"].items() if matches(text, terms)]


def draft(db, text):
    scenarios = identify(text)
    if not scenarios:
        return {
            "question": "要办理设备报修、运营复盘、培训归档还是运输异常？请补充具体事项。"
        }
    if len(scenarios) > 1:
        return {"question": "这里有多项业务，请用分号分开，并分别写清要办理的事项。"}
    scenario = scenarios[0]
    policy = service.SCENARIOS[scenario]
    intent = decisions.interpret(scenario, policy, text)
    config = triage.current(db, scenario)
    if intent["intent"] == "pause" or (
        config["enabled"] and matches(text, config["pause"])
    ):
        return {"stop": "这段话包含暂停条件，请核实原意后再办理。"}
    if intent["intent"] == "ask":
        return {"question": intent["question"]}
    details = RULES["details"].get(scenario)
    if details and not matches(text, details):
        return {"question": RULES["clarify"][scenario]}
    verbs = RULES["requests"][scenario]
    if any(
        prefix + verb in text for prefix in RULES["negative_prefix"] for verb in verbs
    ):
        return {"stop": "检测到否定的办理动作，未提交任何任务。请确认后重新填写。"}
    if not matches(text, verbs):
        return {"question": RULES["clarify"][scenario] + " 请写明办理动作。"}
    steps = workflows.prepare(scenario, policy["tool"], intent["extras"])
    workflows.check(db, steps)
    names = [k for k, _ in steps]
    audit = decisions.audit(
        {"scenario": scenario, "text": text, "actions": names, "policy": policy}
    )
    if not audit["pass"]:
        return {"stop": audit["reason"]}
    return {
        "scenario": scenario,
        "title": policy["title"],
        "text": text,
        "steps": steps,
        "actions": [policy["goal"]] + [planning.LABELS[scenario][x] for x in names[1:]],
        "reviews": governance.POLICY["scenarios"].get(
            scenario, governance.POLICY["default"]
        )
        if governance.owner()
        else 1,
        "rules_revision": config["revision"],
    }


def preview(db, text):
    text = text.strip()
    if not text:
        raise ValueError("请填写需要办理的事项")
    if matches(text, RULES["unsupported"]):
        return {
            "state": "stop",
            "message": "有事项超出当前支持范围，未提交任何任务。请分开处理。",
        }
    if matches(
        text,
        RULES["pause"]
        + triage.DEFAULTS["consult"]
        + triage.DEFAULTS["cancel"]
        + triage.DEFAULTS["uncertain"],
    ) or planning.consultation(text):
        return {
            "state": "stop",
            "message": "包含咨询、取消或待确认的表述。请核实后只填写确定要办理的事项。",
        }
    parts = text
    for delimiter in RULES["split"]:
        parts = parts.replace(delimiter, "；")
    parts = [s.strip(" ，,") for s in parts.split("；") if s.strip(" ，,")]
    for sep in RULES["joins"]:
        separated = []
        for part in parts:
            left, mark, right = part.partition(sep)
            if (
                mark
                and identify(left)
                and identify(right)
                and set(identify(left)) != set(identify(right))
            ):
                separated.extend([left.strip(), right.strip()])
            else:
                separated.append(part)
        parts = separated
    if not 1 <= len(parts) <= 4 or len(set(parts)) != len(parts):
        return {
            "state": "stop",
            "message": "每次可提交一至四项不同的需求，请检查是否有重复。",
        }
    drafts = [draft(db, s) for s in parts]
    for state, key in [("stop", "stop"), ("ask", "question")]:
        questions = [
            {"index": i, "text": parts[i], "question": d[key]}
            for i, d in enumerate(drafts)
            if key in d
        ]
        if questions:
            return {
                "state": state,
                "message": questions[0]["question"],
                "questions": questions,
                "parts": parts,
            }
    raw = json.dumps(
        [workspace.scope.get(), governance.owner(), text, drafts],
        sort_keys=True,
        ensure_ascii=False,
    )
    return {
        "state": "ready",
        "items": drafts,
        "signature": hashlib.sha256(raw.encode()).hexdigest(),
    }


def replay(db, token, signature):
    row = db.execute(
        "SELECT signature,jobs FROM intake_receipts WHERE owner=? AND token=?",
        (governance.owner(), token),
    ).fetchone()
    if row:
        if signature != row[0]:
            raise ValueError("该提交编号已用于其他计划")
        return json.loads(row[1])


def checked(db, text, signature):
    plan = preview(db, text)
    if plan.get("signature") != signature:
        raise ValueError("计划已变化，请重新预览")
    return plan["items"]


def submit(text, token, signature):
    with service.database() as db:
        items = checked(db, text, signature)
        if ids := replay(db, token, signature):
            return ids
    pending = []
    for item in items:
        prepared = service.propose(
            item["scenario"],
            item["text"],
            extra=[s[0] for s in item["steps"][1:]],
            prepare_only=True,
        )
        if prepared[2] != "pass" or prepared[3][1] != item["steps"]:
            raise ValueError(
                "有事项未通过复核，整组未提交。请检查资料或切换到任务处理。"
            )
        prepared[4]["intake"] = {"signature": signature, "count": len(items)}
        pending.append(prepared)
    with service.database() as db, db:
        db.execute("BEGIN IMMEDIATE")
        if ids := replay(db, token, signature):
            return ids
        checked(db, text, signature)
        ids = [runtime.record_locked(db, *p) for p in pending]
        db.execute(
            "INSERT INTO intake_receipts VALUES(?,?,?,?)",
            (governance.owner(), token, signature, json.dumps(ids)),
        )
        return ids


def latest(db, job):
    row = db.execute(
        "SELECT revision,resolved,minutes,note,manual,assisted FROM employee_feedback LEFT JOIN paired_time USING(job,revision) WHERE job=? ORDER BY revision DESC LIMIT 1",
        (job,),
    ).fetchone()
    return (
        {
            "revision": row[0],
            "resolved": bool(row[1]),
            "minutes": row[2],
            "note": row[3],
            "manual": row[4],
            "assisted": row[5],
        }
        if row
        else None
    )


def feedback(db, job, expected, resolved, minutes, note, manual=None, assisted=None):
    if manual is not None or assisted is not None:
        if manual is None or assisted is None or minutes is not None:
            raise ValueError("请成对填写手工与 AI 辅助用时，或只填净省分钟")
        minutes = manual - assisted
    with db:
        db.execute("BEGIN IMMEDIATE")
        info = governance.snapshot(db, job)
        if not info["compatible"] or info["owner"] != governance.owner():
            raise ValueError("仅原提交人可反馈")
        if not db.execute(
            "SELECT 1 FROM jobs WHERE id=? AND status='done'", (job,)
        ).fetchone():
            raise ValueError("请等待执行完成")
        if not resolved and not note.strip():
            raise ValueError("请说明仍未解决的问题")
        if (latest(db, job) or {"revision": 0})["revision"] != expected:
            raise ValueError("反馈已更新，请刷新")
        db.execute(
            "INSERT INTO employee_feedback VALUES(?,?,?,?,?,?)",
            (job, expected + 1, resolved, minutes, note.strip(), time.time()),
        )
        if manual is not None:
            db.execute("INSERT INTO paired_time VALUES(?,?,?,?)",
                       (job, expected + 1, manual, assisted))
        governance.log(
            db, "employee_feedback", job, resolved=resolved, revision=expected + 1
        )
        return latest(db, job)
