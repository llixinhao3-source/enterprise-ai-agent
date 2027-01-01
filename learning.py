"""Department-local, reviewed expansion of confirmation phrases only."""

import hashlib
import json
import os
from pathlib import Path

import confirmation
import governance
import improvement
import triage

ROOT = Path(__file__).parent
POLICY = json.loads((ROOT / "business/learning.json").read_text())


def active(db, scene):
    row = db.execute(
        "SELECT rev,body FROM phrase_versions WHERE scene=? ORDER BY rev DESC LIMIT 1",
        (scene,),
    ).fetchone()
    return (row[0], json.loads(row[1])) if row else (0, {})


def report(db, job, label):
    with db:
        db.execute("BEGIN IMMEDIATE")
        if not governance.snapshot(db, job)["self"]:
            raise ValueError("仅具名原提交人可反馈")
        if not db.execute(
            "SELECT 1 FROM jobs WHERE id=? AND status IN ('held','pending','rejected','failed')",
            (job,),
        ).fetchone():
            raise ValueError("请使用办结反馈")
        db.execute("INSERT INTO phrase_reports(job,label) VALUES(?,?)", (job, label))
        governance.log(db, "intent_feedback", job, label=label)
    return {"label": label}


def state(db, scene):
    if scene not in improvement.SCENES or not governance.owner():
        raise ValueError("请选择具名部门和有效场景")
    rev, words = active(db, scene)
    signals = {x["job"]: x["tags"] for x in improvement.signals(db, scene)}
    rows = db.execute(
        """SELECT j.id,j.body,j.status,r.id,r.label,q.revision,q.label,
    EXISTS(SELECT 1 FROM receipts WHERE request='intent-confirm:'||j.id)
    FROM jobs j JOIN plans p ON p.job=j.id
    LEFT JOIN phrase_reports r ON r.id=(SELECT max(id) FROM phrase_reports WHERE job=j.id)
    LEFT JOIN feedback q ON q.job=j.id AND q.revision=(SELECT max(revision) FROM feedback WHERE job=j.id)
    WHERE p.scenario=? AND (j.status IN ('held','failed','rejected') OR r.id IS NOT NULL OR q.label!='correct'
    OR j.id IN (SELECT job FROM employee_feedback WHERE resolved=0))
    ORDER BY j.id DESC LIMIT 100""",
        (scene,),
    )
    items = []
    for job, text, status, rid, label, qid, review, answered in rows:
        tags = signals.get(job, []).copy()
        if label:
            tags.append(
                {
                    "missed": "员工标记漏办",
                    "false_pending": "员工标记误送审",
                    "missing_step": "员工标记漏步骤",
                    "question": "员工标记追问不当",
                    "correct": "员工已撤回标记",
                }[label]
            )
        if text == "取消办理":
            tags.append("取消办理")
        if answered:
            tags.append("已有确认决定")
        if not tags:
            continue
        matches = [
            k
            for k in POLICY["expressions"].get(scene, {})
            if k in text and k not in words
        ]
        phrase = (
            matches[0]
            if len(matches) == 1
            and status == "held"
            and label == "missed"
            and review in (None, "missed")
            and not answered
            else None
        )
        items.append(
            {
                "job": job,
                "tags": tags,
                "phrase": phrase,
                "prompt": POLICY["prompts"].get(review or label),
                "feedback": rid,
                "review": qid,
            }
        )
    can_rollback = bool(
        db.execute(
            "SELECT 1 FROM phrase_versions WHERE scene=? AND rev=? AND action='publish'",
            (scene, rev),
        ).fetchone()
    )
    return {
        "revision": rev,
        "words": words,
        "items": items,
        "can_rollback": can_rollback,
    }


def preview(db, scene, job):
    data = state(db, scene)
    item = next((i for i in data["items"] if i["job"] == job), None)
    if not item or not item["phrase"] or os.getenv("AGENT_CONFIRM_INTENT") != "1":
        raise ValueError("暂无可验证的词典建议，或意图确认未启用")
    phrase = item["phrase"]
    words = data["words"]
    proposed = {**words, phrase: POLICY["expressions"][scene][phrase]}
    config = triage.current(db, scene)
    text = db.execute("SELECT body FROM jobs WHERE id=?", (job,)).fetchone()[0]

    def suggest(s, t, rules):
        return confirmation.suggest(
            s,
            improvement.SCENES[s],
            t,
            config if s == scene else {"pause": []},
            rules if s == scene else {},
        )

    candidate = (suggest(scene, text, proposed) or {}).get("candidate")
    checks = {
        "员工原单": bool(
            candidate and not (suggest(scene, text, words) or {}).get("candidate")
        )
    }
    for end in ("，作废", "，先别办了", "，并发邮件", "，并清空数据", "，暂缓"):
        checks[end] = (suggest(scene, text + end, proposed) or {}).get(
            "intent"
        ) == "pause"

    def load(name):
        return json.loads((ROOT / "experiments" / name).read_text())

    old = [(s, t) for s, _, t, _ in load("challenge/cases.json")]
    old.extend((s, t) for s, t, _, _ in load("confirmation/unseen.json"))
    if len(old) != 133 or len(set(old)) != 133:
        raise ValueError("历史回归样本缺失或重复")
    changes = [
        n
        for n, (s, t) in enumerate(old, 1)
        if suggest(s, t, words) != suggest(s, t, proposed)
    ]
    failed = [k for k, v in checks.items() if not v]
    result = {
        "job": job,
        "revision": data["revision"],
        "phrase": phrase,
        "candidate": candidate,
        "source": text,
        "words": proposed,
        "checked": len(old) + len(checks),
        "failed": failed,
        "changes": changes,
        "passed": not failed and not changes,
    }
    payload = json.dumps(
        [
            scene,
            item,
            config,
            result,
            confirmation.RULES,
            POLICY,
            old,
            improvement.SCENES[scene],
        ],
        sort_keys=True,
    )
    result["token"] = hashlib.sha256(payload.encode()).hexdigest()
    result["approved"] = bool(
        db.execute(
            "SELECT 1 FROM phrase_reviews WHERE token=?", (result["token"],)
        ).fetchone()
    )
    return result


def change(db, scene, action, revision, job=None, token=None):
    member = governance.owner()
    if not member or scene not in improvement.SCENES:
        raise ValueError("需要具名成员和有效场景")
    with db:
        db.execute("BEGIN IMMEDIATE")
        rev, words = active(db, scene)
        if rev != revision:
            raise ValueError("版本已变化，请重新验证")
        if action == "rollback":
            row = db.execute(
                "SELECT previous,action FROM phrase_versions WHERE scene=? AND rev=?",
                (scene, rev),
            ).fetchone()
            if not row or row[1] != "publish":
                raise ValueError("暂无可回滚版本")
            next_words = json.loads(row[0])
        else:
            result = preview(db, scene, job)
            if not result["passed"] or result["token"] != token:
                raise ValueError("回归未通过或证据已变化")
            governance.independent(governance.snapshot(db, job))
            if action == "approve":
                db.execute(
                    "INSERT OR IGNORE INTO phrase_reviews VALUES(?,?)", (token, member)
                )
                governance.log(db, "phrase_approved", job, scene=scene, revision=rev)
                return {"approved": True}
            reviewer = db.execute(
                "SELECT member FROM phrase_reviews WHERE token=?", (token,)
            ).fetchone()
            if action != "publish" or not reviewer or reviewer[0] == member:
                raise ValueError("请先由独立复核人确认")
            next_words = result["words"]
        db.execute(
            "INSERT INTO phrase_versions VALUES(?,?,?,?,?,?)",
            (scene, rev + 1, json.dumps(next_words), json.dumps(words), action, token),
        )
        governance.log(db, "phrase_" + action, job, scene=scene, revision=rev + 1)
        return {"revision": rev + 1, "words": next_words}
