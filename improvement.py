"""Department-local, reviewed regressions for the single-turn planner."""

import hashlib
import json
import os
import time
import uuid
from pathlib import Path

import decisions
import evidence
import governance
import model_checks
import model_gateway
import model_policy
import planning
import quality
import resource_center

ROOT = Path(__file__).parent / "business"
POLICY = json.loads((ROOT / "improvement.json").read_text())
SCENES = json.loads((ROOT / "scenarios.json").read_text())
FIXED = json.loads((ROOT / "plan_cases.json").read_text())


def active(db, scene):
    row = db.execute(
        "SELECT body FROM planner_releases WHERE scene=? ORDER BY revision DESC LIMIT 1",
        (scene,),
    ).fetchone()
    if row:
        return json.loads(row[0])["current"]
    return {"model": planning.route(scene), "prompt": "v1", "revision": 0}


def signals(db, scene):
    rows = db.execute(
        """SELECT j.id,j.status,f.resolved,f.minutes,f.note,q.label,c.payload
      FROM jobs j JOIN plans p ON j.id=p.job
      LEFT JOIN context c ON c.job=j.id
      LEFT JOIN employee_feedback f ON f.job=j.id AND f.revision=(
        SELECT max(revision) FROM employee_feedback WHERE job=j.id)
      LEFT JOIN feedback q ON q.job=j.id AND q.revision=(
        SELECT max(revision) FROM feedback WHERE job=j.id)
      WHERE p.scenario=? AND (j.status IN ('failed','held','rejected') OR
        f.resolved=0 OR f.minutes<0 OR q.label!='correct')
      ORDER BY j.id DESC LIMIT 100""",
        (scene,),
    )
    result = []
    for job, status, resolved, minutes, note, label, context in rows:
        tags = []
        if status in ("held", "failed", "rejected"):
            tags.append(quality.category(status, json.loads(context or "{}") or {}))
        if label and label != "correct":
            tags.append(quality.LABELS.get(label, "人工标记"))
        if resolved == 0:
            tags.append(
                next(
                    (
                        k
                        for k, words in POLICY["signals"].items()
                        if any(w in (note or "") for w in words)
                    ),
                    "仍未解决",
                )
            )
        if minutes is not None and minutes < 0:
            tags.append("用时增加")
        result.append({"job": job, "tags": tags})
    return result


def cases(db, scene):
    return [
        {"job": j, "revision": v, "text": t, "expected": e}
        for j, v, t, e in db.execute(
            "SELECT job,revision,body,expected FROM regression_cases WHERE scene=? ORDER BY job",
            (scene,),
        )
    ]


def save(db, scene, job, revision, text, expected):
    with db:
        db.execute("BEGIN IMMEDIATE")
        existing = cases(db, scene)
        current = next((x for x in existing if x["job"] == job), None)
        if not current and job not in {r["job"] for r in signals(db, scene)}:
            raise ValueError("请从本场景待复核任务选择")
        if revision != (current["revision"] if current else 0):
            raise ValueError("案例已变更，请刷新")
        text = text.strip()
        if not text and current:
            text, expected = "", ""
        elif not text or expected not in planning.choices(scene):
            raise ValueError("请填写脱敏案例和预期动作")
        if text:
            others = [c["text"] for c in existing if c["job"] != job and c["text"]]
            if (
                len(others) >= POLICY["max_cases"]
                or text in others
                or any(s == scene and q == text for s, q, _, _ in FIXED)
            ):
                raise ValueError("案例重复或超过场景上限")
        db.execute(
            "INSERT OR REPLACE INTO regression_cases VALUES(?,?,?,?,?)",
            (job, scene, revision + 1, text, expected),
        )
        db.execute("DELETE FROM experiment_head WHERE scene=?", (scene,))
        governance.log(
            db, "case_reviewed", job, revision=revision + 1, included=bool(text)
        )


def suite(db, scene):
    choices = planning.choices(scene)
    rows = []
    for s, text, _, actions in FIXED:
        if s == scene:
            expected = next(
                k for k, v in choices.items() if v == (actions[1:] if actions else None)
            )
            rows.append({"text": text, "expected": expected, "job": None})
    return rows + [r for r in cases(db, scene) if r["text"]]


def config(db, scene, variant):
    if scene not in SCENES or variant not in ("prompt", "model"):
        raise ValueError("无效实验")
    base = active(db, scene)
    candidate = {"model": base["model"], "prompt": base["prompt"]}
    if variant == "prompt":
        candidate["prompt"] = os.getenv("PLANNER_PROMPT_CANDIDATE", "v3")
        if (
            candidate["prompt"] not in planning.PROMPTS
            or candidate["prompt"] == base["prompt"]
        ):
            raise ValueError("请配置不同的候选提示词版本")
    else:
        candidate["model"] = os.getenv("PLANNER_CANDIDATE")
    if not base["model"] or not candidate["model"] or not planning.route(scene):
        raise ValueError("请配置本地规划模型和候选模型")
    if (
        model_policy.current(db, scene)["simple"]
        or any(x["model"] in model_gateway.routes() for x in (base, candidate))
        or os.getenv("AGENT_RAG") not in (None, "", "tags")
    ):
        raise ValueError("本实验仅支持标签检索与默认直连模型")
    items = suite(db, scene)
    spec = [
        scene,
        base,
        candidate,
        POLICY,
        items,
        SCENES[scene],
        planning.PROMPTS,
        planning.choices(scene),
        evidence.DOCS[scene],
        decisions.RULES,
        planning.LIMITS,
        model_policy.current(db, scene),
    ]
    stamp = hashlib.sha256(json.dumps(spec, sort_keys=True).encode()).hexdigest()
    return base, candidate, items, stamp


def score(database, scene, target, items):
    times, misses = [], []
    for n, row in enumerate(items, 1):
        text = row["text"]
        intent = decisions.interpret(scene, SCENES[scene], text)
        source = evidence.retrieve({"scenario": scene, "text": text})["source"]
        started = time.perf_counter()
        with (
            model_gateway.admission(database, "selector"),
            resource_center.track(database, "selector", target["model"]) as usage,
        ):
            answer = planning.select(
                {
                    "scenario": scene,
                    "model": target["model"],
                    "prompt_version": target["prompt"],
                    "text": text,
                    "goal": SCENES[scene]["goal"],
                    "source": source["text"] if source else "",
                    "extras": intent["extras"],
                }
            )
            usage.extend(answer["usage"])
        times.append(round(1000 * (time.perf_counter() - started), 2))
        if answer["choice"] != row["expected"]:
            misses.append(
                {
                    "number": n,
                    "job": row["job"],
                    "expected": row["expected"],
                    "actual": answer["choice"],
                }
            )
    return dict(
        **target,
        correct=len(items) - len(misses),
        misses=misses,
        p95_ms=sorted(times)[(95 * len(times) - 1) // 100],
    )


def evaluate(database, scene, variant):
    batch = uuid.uuid4().hex
    with database() as db, db:
        db.execute("BEGIN IMMEDIATE")
        base, candidate, items, stamp = config(db, scene, variant)
        db.execute("INSERT OR REPLACE INTO experiment_head VALUES(?,?)", (scene, batch))
    names = {base["model"], candidate["model"]}
    digests = model_checks.identities(names)
    if variant == "model" and len(set(digests.values())) < 2:
        raise ValueError("两个模型版本相同")
    results = [score(database, scene, target, items) for target in (base, candidate)]
    old, new = results
    reasons = []
    if new["correct"] < old["correct"]:
        reasons.append("正确数下降")
    if any(m["expected"] == "暂停" for m in new["misses"]):
        reasons.append("应暂停的请求被放行")
    if new["misses"]:
        reasons.append("候选未通过全部回归题")
    if new["p95_ms"] > POLICY["max_p95_ms"]:
        reasons.append("候选耗时超限")
    if model_checks.identities(names) != digests:
        raise ValueError("模型已变更")
    body = {
        "batch": batch,
        "variant": variant,
        "stamp": stamp,
        "digests": digests,
        "results": results,
        "size": len(items),
        "reasons": reasons,
    }
    with database() as db, db:
        db.execute("BEGIN IMMEDIATE")
        if not valid(db, scene, body):
            raise ValueError("实验条件已变化，请重测")
        run = db.execute(
            "INSERT INTO experiments(scene,body) VALUES(?,?)", (scene, json.dumps(body))
        ).lastrowid
        governance.log(
            db, "planner_evaluated", scene=scene, run=run, passed=not reasons
        )
    return run


def valid(db, scene, body):
    head = db.execute(
        "SELECT batch FROM experiment_head WHERE scene=?", (scene,)
    ).fetchone()
    return (
        head == (body["batch"],)
        and config(db, scene, body["variant"])[3] == body["stamp"]
    )


def latest(db, scene):
    row = db.execute(
        "SELECT id,body FROM experiments WHERE scene=? ORDER BY id DESC LIMIT 1",
        (scene,),
    ).fetchone()
    return dict(id=row[0], **json.loads(row[1])) if row else None


def publish(db, scene, revision, action, run):
    # Inventory reads can be slow. Recheck the selected release under the write lock.
    if action == "promote":
        proof = latest(db, scene)
        if (
            not proof
            or proof["id"] != run
            or proof["reasons"]
            or not valid(db, scene, proof)
        ):
            raise ValueError("请先通过当前版本的回归评测")
        if model_checks.identities(proof["digests"]) != proof["digests"]:
            raise ValueError("模型内容发生变化")
    elif action == "rollback":
        row = db.execute(
            "SELECT body FROM planner_releases WHERE scene=? AND revision=?",
            (scene, revision),
        ).fetchone()
        if not row or json.loads(row[0])["action"] != "promote":
            raise ValueError("没有可回滚版本")
        record = json.loads(row[0])
        name = record["previous"]["model"]
        proof = json.loads(
            db.execute(
                "SELECT body FROM experiments WHERE id=? AND scene=?",
                (record["run"], scene),
            ).fetchone()[0]
        )
        if model_checks.identities([name])[name] != proof["digests"][name]:
            raise ValueError("旧模型版本已变化，请先恢复原版本")
    else:
        raise ValueError("未知发布动作")
    with db:
        db.execute("BEGIN IMMEDIATE")
        base = active(db, scene)
        if base["revision"] != revision:
            raise ValueError("发布版本已变化")
        if action == "promote":
            check = latest(db, scene)
            if (
                not check
                or run != check["id"]
                or check["reasons"]
                or not valid(db, scene, check)
            ):
                raise ValueError("请先通过当前版本的回归评测")
            target = check["results"][1]
        else:
            row = db.execute(
                "SELECT body FROM planner_releases WHERE scene=? AND revision=?",
                (scene, revision),
            ).fetchone()
            if not row or json.loads(row[0])["action"] != "promote":
                raise ValueError("没有可回滚版本")
            target = json.loads(row[0])["previous"]
            run = None
        current = {
            "revision": revision + 1,
            "model": target["model"],
            "prompt": target["prompt"],
        }
        db.execute(
            "INSERT INTO planner_releases(scene,revision,body) VALUES(?,?,?)",
            (
                scene,
                revision + 1,
                json.dumps(
                    {"current": current, "previous": base, "action": action, "run": run}
                ),
            ),
        )
        governance.log(
            db, "planner_" + action, scene=scene, revision=revision + 1, run=run
        )


def dashboard(db, scene):
    if scene not in SCENES:
        raise ValueError("未知场景")
    check = latest(db, scene)
    if check:
        try:
            check["stale"] = not valid(db, scene, check)
        except ValueError:
            check["stale"] = True
        del check["digests"], check["stamp"], check["batch"]
    history = [
        json.loads(row[0])
        for row in db.execute(
            "SELECT body FROM planner_releases WHERE scene=? ORDER BY revision DESC LIMIT 10",
            (scene,),
        )
    ]
    return {
        "scene": scene,
        "active": active(db, scene),
        "choices": list(planning.choices(scene)),
        "signals": signals(db, scene),
        "cases": cases(db, scene),
        "size": len(suite(db, scene)),
        "check": check,
        "history": history,
        "candidate": os.getenv("PLANNER_CANDIDATE"),
        "prompt_candidate": os.getenv("PLANNER_PROMPT_CANDIDATE", "v3"),
    }
