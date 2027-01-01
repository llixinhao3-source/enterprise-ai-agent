"""Department-local review of negative outcomes. Never return raw feedback."""

import json
from pathlib import Path

import governance
import improvement
import planning

RULES = json.loads((Path(__file__).parent / "business/diagnosis.json").read_text())


def issues(db, period, job=None):
    rows = db.execute(
        """
        SELECT j.id,p.scenario,j.status,f.revision,f.resolved,f.minutes,f.note,
               r.revision,r.cause,r.feedback,r.status,c.revision,c.body
        FROM jobs j JOIN plans p ON p.job=j.id
        LEFT JOIN employee_feedback f ON f.job=j.id AND f.revision=(
            SELECT max(revision) FROM employee_feedback WHERE job=j.id)
        LEFT JOIN diagnoses r ON r.job=j.id
        LEFT JOIN regression_cases c ON c.job=j.id AND c.scene=p.scenario
        WHERE strftime('%Y-%m',j.created,'+8 hours')=? AND (? IS NULL OR j.id=?)
        AND (j.status='failed' OR (j.status='done' AND (f.resolved=0 OR f.minutes<0)))
        ORDER BY j.id DESC""",
        (period, job, job),
    )
    for (
        key,
        scene,
        state,
        rev,
        solved,
        minutes,
        note,
        version,
        cause,
        seen,
        prior,
        case,
        body,
    ) in rows:
        if scene not in improvement.SCENES:
            continue
        tags = []
        if state == "failed":
            tags.append("工具执行失败")
        if solved == 0:
            tags.append(improvement.feedback_tag(note))
        if minutes is not None and minutes < 0:
            tags.append("用时增加")
        current = cause if prior == state and seen == (rev or 0) else None
        yield {
            "job": key,
            "scene": scene,
            "status": state,
            "feedback": rev or 0,
            "tags": tags,
            "minutes": minutes,
            "unresolved": solved == 0,
            "revision": version or 0,
            "cause": current,
            "case_revision": case or 0,
            "included": bool(body),
            "hint": RULES["hints"][tags[0]],
        }


def report(db, period, groups):
    entries = list(issues(db, period))
    entries.sort(key=lambda x: (bool(x["cause"]), x["minutes"] or 0))
    scopes = {}
    for entry in entries:
        scene = entry["scene"]
        if scene in scopes:
            continue
        g = groups[scene]
        n = g["feedback"]
        missed = n - g["resolved"]
        enough = n >= RULES["minimum_feedback"]
        scopes[scene] = {
            "choices": list(planning.choices(scene)),
            "feedback": n,
            "unresolved": missed,
            "minimum": RULES["minimum_feedback"],
            "threshold": RULES["unresolved_percent"],
            "alert": enough and missed * 100 >= n * RULES["unresolved_percent"],
            "enabled": not db.execute(
                "SELECT 1 FROM trials WHERE scene=? AND state='active'", (scene,)
            ).fetchone(),
        }
    return {"items": entries, "scopes": scopes, "actions": RULES["actions"]}


def review(
    db,
    scene,
    period,
    job,
    status,
    feedback,
    revision,
    case_revision,
    cause,
    text,
    expected,
):
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = next(issues(db, period, job), None)
        if not row or (scene, status, feedback, revision, case_revision) != (
            row["scene"],
            row["status"],
            row["feedback"],
            row["revision"],
            row["case_revision"],
        ):
            raise ValueError("任务、反馈或案例已变化，请刷新月报后复核")
        if cause not in RULES["actions"]:
            raise ValueError("请选择复核结论")
        if cause == "planner":
            if not text.strip() or not expected:
                raise ValueError("请填写脱敏案例和预期动作")
            improvement.save_locked(
                db, scene, job, case_revision, text, expected, verified=True
            )
        elif text or expected:
            raise ValueError("仅规划问题可附带评测题")
        db.execute(
            """INSERT OR REPLACE INTO diagnoses(job,revision,cause,feedback,status)
                      VALUES(?,?,?,?,?)""",
            (job, revision + 1, cause, feedback, status),
        )
        governance.log(
            db,
            "diagnosis_reviewed",
            job,
            scene=scene,
            cause=cause,
            revision=revision + 1,
            feedback=feedback,
            period=period,
        )
