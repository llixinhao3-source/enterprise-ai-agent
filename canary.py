"""Paired planning, no tool execution. Each workspace owns its rollout history."""

import json
import time
import zlib
from decimal import Decimal
from pathlib import Path

import governance
import improvement
import model_checks
import planning
import workspace

RULES = json.loads((Path(__file__).parent / "business/canary.json").read_text())


def bucket(department, scene, member):
    return zlib.crc32(f"{department}/{scene}/{member}".encode()) % 100


def current(db, scene):
    row = db.execute(
        "SELECT id,run,percent,body FROM trials WHERE scene=? AND state='active'",
        (scene,),
    ).fetchone()
    if row:
        return dict(id=row[0], run=row[1], percent=row[2], **json.loads(row[3]))


def idle(db, scene):
    if current(db, scene):
        raise ValueError("请先停止当前灰度或影子对照")


def stop(db, scene, trial, reason):
    changed = db.execute(
        """UPDATE trials SET state=?,reason=?,ended=CURRENT_TIMESTAMP
        WHERE id=? AND scene=? AND state='active'""",
        ("reverted" if reason else "stopped", reason, trial, scene),
    ).rowcount
    if not changed:
        raise ValueError("该批次已结束，请刷新")
    if reason:
        db.execute("DELETE FROM experiment_head WHERE scene=?", (scene,))
    governance.log(
        db,
        "canary_reverted" if reason else "canary_stopped",
        scene=scene,
        trial=trial,
        reason=reason,
    )


def change(db, scene, action, run, percent, trial):
    if scene not in improvement.SCENES:
        raise ValueError("未知场景")
    if action == "stop":
        with db:
            db.execute("BEGIN IMMEDIATE")
            stop(db, scene, trial, "")
        return
    if percent and (not governance.owner() or not workspace.scope.get()):
        raise ValueError("员工灰度需要具名部门")
    proof = improvement.latest(db, scene)
    if (
        not proof
        or run != proof["id"]
        or proof["reasons"]
        or not improvement.valid(db, scene, proof)
    ):
        raise ValueError("请先通过本场景最新评测")
    if model_checks.identities(proof["digests"]) != proof["digests"]:
        raise ValueError("模型已变化，请重新评测")
    with db:
        db.execute("BEGIN IMMEDIATE")
        if not improvement.valid(db, scene, proof):
            raise ValueError("评测已变化")
        prev = current(db, scene)
        if trial != (prev["id"] if prev else None):
            raise ValueError("灰度批次已变化")
        if prev:
            stop(db, scene, prev["id"], "")
        base, candidate = proof["results"]
        target = {k: candidate[k] for k in ("model", "prompt")}
        body = {
            "target": target,
            "base": {k: base[k] for k in ("model", "prompt", "revision")},
            "limits": RULES,
        }
        tid = db.execute(
            "INSERT INTO trials(scene,run,percent,body,state) VALUES(?,?,?,?,'active')",
            (scene, run, percent, json.dumps(body)),
        ).lastrowid
        governance.log(
            db, "canary_started", scene=scene, trial=tid, run=run, percent=percent
        )


def covered(database, scene, release):
    with database() as db, db:
        t = current(db, scene)
        if not t or t["base"] != release:
            return None
        proof = improvement.latest(db, scene)
        try:
            valid = (
                proof
                and t["run"] == proof["id"]
                and improvement.valid(db, scene, proof)
            )
        except ValueError:
            valid = False
        if not valid:
            db.execute("BEGIN IMMEDIATE")
            if (current(db, scene) or {}).get("id") == t["id"]:
                stop(db, scene, t["id"], "评测配置已变更")
            return None
        if not t["percent"] or (
            governance.owner()
            and bucket(workspace.scope.get(), scene, governance.owner()) < t["percent"]
        ):
            return t


def measure(result, ms):
    prices = [row.get("estimated_cny") for row in result.get("usage", [])]
    cost = (
        str(sum(Decimal(v) for v in prices)) if prices and None not in prices else None
    )
    return {"choice": result.get("choice"), "ms": round(ms, 2), "cny": cost}


def compare(database, scene, release, data, baseline, ms, invoke, *, routed=False):
    t = covered(database, scene, release)
    if not t:
        return None, None
    target = {**t["target"], "model":data["model"]} if routed else t["target"]
    started = time.perf_counter()
    candidate = None
    reason = ""
    try:
        candidate = invoke(
            dict(data, model=target["model"], prompt_version=target["prompt"])
        )
        if (
            not isinstance(candidate, dict)
            or not isinstance(candidate.get("usage"), list)
            or not isinstance(candidate.get("choice"), str)
            or candidate["choice"] not in planning.choices(scene)
        ):
            raise ValueError("无效动作")
    except ValueError:
        reason = "候选调用失败或额度不足"
        candidate = None
    elapsed = 1000 * (time.perf_counter() - started)
    pair = [measure(baseline, ms), measure(candidate or {}, elapsed)]
    if not reason and elapsed > t["limits"]["max_candidate_ms"]:
        reason = "候选耗时超限"
    with database() as db, db:
        db.execute("BEGIN IMMEDIATE")
        if (current(db, scene) or {}).get("id") != t["id"]:
            return None, None
        used = bool(t["percent"] and not reason)
        key = db.execute(
            "INSERT INTO comparisons(trial,pair,served) VALUES(?,?,?)",
            (t["id"], json.dumps(pair), used),
        ).lastrowid
        if reason:
            stop(db, scene, t["id"], reason)
        meta = {"trial": t["id"], "sample": key, "candidate": used, "run": t["run"]}
    return meta, {"result": candidate, "target": target} if used else None


def metrics(db, trial, limit):
    rows = db.execute(
        """SELECT id,job,pair,served,expected FROM comparisons
        WHERE trial=? ORDER BY id DESC LIMIT ?""",
        (trial, limit),
    ).fetchall()
    recent = [
        {
            "id": i,
            "job": j,
            "pair": json.loads(p),
            "served": bool(s and j),
            "expected": e,
        }
        for i, j, p, s, e in rows
    ]
    sides = []
    for side in (0, 1):
        samples = [x["pair"][side] for x in recent]
        times = sorted(x["ms"] for x in samples)
        prices = [Decimal(x["cny"]) for x in samples if x["cny"] is not None]
        sides.append(
            {
                "correct": sum(
                    r["pair"][side]["choice"] == r["expected"]
                    for r in recent
                    if r["expected"]
                ),
                "p95": times[(95 * len(times) - 1) // 100] if times else None,
                "known_cny": str(sum(prices)),
                "unknown": len(samples) - len(prices),
            }
        )
    return {
        "sides": sides,
        "recent": recent,
        "reviewed": sum(bool(r["expected"]) for r in recent),
        "differences": sum(
            r["pair"][0]["choice"] != r["pair"][1]["choice"]
            for r in recent
            if r["pair"][1]["choice"]
        ),
        "served": sum(r["served"] for r in recent),
    }


def review(db, scene, trial, sample, expected):
    if scene not in improvement.SCENES or expected not in planning.choices(scene):
        raise ValueError("无效复核结果")
    with db:
        db.execute("BEGIN IMMEDIATE")
        t = current(db, scene)
        if not t or trial != t["id"]:
            raise ValueError("批次已变更")
        row = db.execute(
            """SELECT pair FROM comparisons WHERE trial=? AND id=?
            AND job IS NOT NULL AND expected IS NULL
            AND id IN (SELECT id FROM comparisons WHERE trial=? ORDER BY id DESC LIMIT ?)""",
            (trial, sample, trial, t["limits"]["window"]),
        ).fetchone()
        if not row:
            raise ValueError("样本已复核或无对应任务")
        db.execute("UPDATE comparisons SET expected=? WHERE id=?", (expected, sample))
        governance.log(
            db,
            "canary_reviewed",
            scene=scene,
            trial=trial,
            sample=sample,
            expected=expected,
        )
        limits = t["limits"]
        view = metrics(db, trial, limits["window"])
        n = view["reviewed"]
        old, new = view["sides"]
        if expected == "暂停" and json.loads(row[0])[1]["choice"] != "暂停":
            stop(db, scene, trial, "人工确认候选误放行")
        elif (
            n >= limits["min_reviews"]
            and (old["correct"] - new["correct"]) * 100 >= limits["max_drop_points"] * n
        ):
            stop(db, scene, trial, "候选人工复核正确率下降")


def dashboard(db, scene):
    history = [
        dict(
            id=i,
            run=r,
            percent=p,
            state=s,
            reason=reason,
            at=at,
            ended=end,
            **json.loads(body),
        )
        for i, r, p, s, reason, at, end, body in db.execute(
            "SELECT id,run,percent,state,reason,at,ended,body FROM trials WHERE scene=? ORDER BY id DESC LIMIT 10",
            (scene,),
        )
    ]
    return {
        "named": bool(governance.owner() and workspace.scope.get()),
        "history": history,
        "stats": metrics(db, history[0]["id"], history[0]["limits"]["window"])
        if history
        else None,
    }
