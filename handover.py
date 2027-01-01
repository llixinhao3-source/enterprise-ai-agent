"""Versioned workflow rollout. Checks do not write tickets or execute models."""

import json
from pathlib import Path

import decisions
import governance
import planning
import tool_gateway
import workflows
import workspace

ROOT = Path(__file__).parent / "business"
TEMPLATES = json.loads((ROOT / "delivery.json").read_text())
SCENES = json.loads((ROOT / "scenarios.json").read_text())


def minimum(scene):
    return governance.POLICY["scenarios"].get(scene, governance.POLICY["default"])


def choose(scene, text, extra):
    intent = decisions.interpret(scene, SCENES[scene], text)
    if intent["intent"] != "request" or not set(intent["extras"]).issubset(extra):
        return None
    return intent["extras"]


def preview(scene, extra):
    sample = TEMPLATES[scene]
    main = SCENES[scene]["tool"]
    tests = [(sample["request"], [main]), (sample["stop"], [])]
    for key, phrase in sample["extras"].items():
        tests.append((sample["request"] + phrase, [main, key] if key in extra else []))
    if len(extra) > 1:
        tests.append(
            (
                sample["request"] + "".join(sample["extras"][k] for k in extra),
                [main, *extra],
            )
        )
    rows = []
    for text, expected in tests:
        picked = choose(scene, text, extra)
        actual = (
            []
            if picked is None
            else [k for k, _ in workflows.prepare(scene, main, picked)]
        )
        rows.append(
            {
                "text": text,
                "expected": expected,
                "actual": actual,
                "ok": actual == expected,
            }
        )
    return rows


def readiness(db, scene, extra, approvals):
    reasons = []
    names = [k for k, _ in workflows.prepare(scene, SCENES[scene]["tool"], extra)]
    roster = tool_gateway.roster()
    senders = set(roster["submitter"])
    reviewers = set(roster["reviewer"])
    if not workspace.scope.get() or not governance.owner():
        reasons.append("需要具名部门与独立审批账号")
    if approvals < minimum(scene):
        reasons.append("审批人数低于业务最低要求")
    off = workflows.disabled(db)
    for k in names:
        policy = tool_gateway.policy(db, k)
        access = tool_gateway.controls(db, k)
        if k in off:
            reasons.append(f"{k} 已停用")
        if policy["allowed"] is not None and scene not in policy["allowed"]:
            reasons.append(f"{k} 未授权给本场景")
        if (
            policy["daily_limit"] is not None
            and policy["used"] >= policy["daily_limit"]
        ):
            reasons.append(f"{k} 今日额度已用完")
        if access["submitters"] is not None:
            senders.intersection_update(access["submitters"])
        if access["reviewers"] is not None:
            reviewers.intersection_update(access["reviewers"])
    eligible = {s for s in senders if len(reviewers - {s}) >= approvals}
    if not eligible:
        reasons.append("没有同时满足工具权限和独立审批人数的提交人")
    return reasons, eligible


def validate_submit(db, scene, config):
    reasons, eligible = readiness(
        db, scene, config["extra"], config["delivery"]["approvals"]
    )
    if reasons or governance.owner() not in eligible:
        raise ValueError(
            "；".join(reasons) if reasons else "当前提交人缺少工具权限或独立审批人"
        )


def inspect(db, scene, extra, approvals, target, samples):
    if scene not in TEMPLATES:
        raise ValueError("未知交付模板")
    ordered = [k for k in TEMPLATES[scene]["extras"] if k in extra]
    if len(ordered) != len(extra):
        raise ValueError("附加步骤重复或越界")
    reasons, eligible = readiness(db, scene, ordered, approvals)
    tests = preview(scene, ordered)
    if not all(r["ok"] for r in tests):
        reasons.append("业务样例未全部通过")
    return {
        "scene": scene,
        "extra": ordered,
        "approvals": approvals,
        "target": target,
        "samples": samples,
        "tests": tests,
        "blockers": reasons,
        "eligible": len(eligible),
    }


def monitor(db, scene, revision, config):
    count, done, failed = db.execute(
        """
        SELECT count(*),coalesce(sum(j.status='done'),0),coalesce(sum(j.status='failed'),0)
        FROM jobs j JOIN plans p ON p.job=j.id JOIN context c ON c.job=j.id
        WHERE p.scenario=? AND json_extract(c.payload,'$.revision')=?""",
        (scene, revision),
    ).fetchone()
    thresholds = config["delivery"]
    state = (
        "样本不足"
        if count < thresholds["samples"]
        else ("达标" if done * 100 >= count * thresholds["target"] else "未达标")
    )
    return {
        "revision": revision,
        "total": count,
        "done": done,
        "failed": failed,
        "state": state,
        "extra": config["extra"],
        **thresholds,
    }


def catalog(db):
    result = {}
    for scene, t in TEMPLATES.items():
        versions = workspace.versions(db, scene)
        saved = [v for v in versions if "delivery" in v["config"]][:10]
        history = [monitor(db, scene, x["revision"], x["config"]) for x in saved]
        result[scene] = {
            **t,
            "main": SCENES[scene]["tool"],
            "labels": planning.LABELS[scene],
            "minimum": minimum(scene),
            "expected": versions[0]["revision"] if versions else 0,
            "history": history,
        }
    return result


def check(db, action, expected, **settings):
    with db:
        db.execute("BEGIN IMMEDIATE" if action == "save" else "BEGIN")
        result = inspect(db, **settings)
        scene = result["scene"]
        current = db.execute(
            "SELECT coalesce(max(revision),0) FROM versions WHERE scenario=?", (scene,)
        ).fetchone()[0]
        if current != expected:
            raise ValueError("版本已变化，请刷新")
        if action == "save":
            if result["blockers"]:
                raise ValueError("交付检查未通过，请重新检查")
            config = {
                "branch": None,
                "extra": result["extra"],
                "delivery": {k: result[k] for k in ("approvals", "target", "samples")},
            }
            revision = workspace.save_locked(db, scene, expected, config)
            governance.log(
                db,
                "delivery_saved",
                scene=scene,
                revision=revision,
                **config["delivery"],
            )
            result["revision"] = revision
        return result
