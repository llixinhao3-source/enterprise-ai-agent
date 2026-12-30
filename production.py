"""Department-local production, with an independent review of each asset request."""

import hashlib
import json
import os
import time
import uuid
from contextlib import nullcontext
from pathlib import Path

import file_tools
import governance
import media_planning as planner
import media_probe
import media_release as release
import model_gateway
import model_policy

RULES = json.loads((Path(__file__).parent / "business/production.json").read_text())
SCHEMA = (
    release.SCHEMA
    + """
CREATE TABLE IF NOT EXISTS media_previews(revision TEXT PRIMARY KEY,choice TEXT,via TEXT,model TEXT,expires REAL);
CREATE TABLE IF NOT EXISTS media_checks(id TEXT PRIMARY KEY,reason TEXT);
CREATE TABLE IF NOT EXISTS productions(
 id TEXT PRIMARY KEY,job INTEGER,goal TEXT,engine TEXT,template INTEGER,caption TEXT,
 digest TEXT,size INTEGER,price INTEGER,state TEXT,attempt INTEGER DEFAULT 0,
 updated REAL,source BLOB,artifact BLOB,prompt TEXT,completed INTEGER DEFAULT 0);
CREATE TABLE IF NOT EXISTS production_links(child TEXT PRIMARY KEY,parent TEXT UNIQUE);
CREATE TABLE IF NOT EXISTS production_feedback(id TEXT PRIMARY KEY,adopted INTEGER);
CREATE INDEX IF NOT EXISTS production_job ON productions(job);
CREATE INDEX IF NOT EXISTS production_queue ON productions(state,updated);
"""
)


def options(scene):
    enabled = set(os.getenv("PRODUCTION_GOALS", "").split(","))
    return {k: v for k, v in RULES.items() if k in enabled and scene in v["scenes"]}


def catalog(db, job):
    info = governance.snapshot(db, job)
    if not info["compatible"]:
        raise ValueError("身份模式已变化")
    row = db.execute(
        "SELECT scenario FROM plans JOIN jobs ON jobs.id=plans.job WHERE job=? AND status='done'",
        (job,),
    ).fetchone()
    if not row:
        raise ValueError("请先完成原单")
    cursor = db.execute(
        "SELECT id,goal,engine,caption,digest,size,state,attempt,price,adopted,parent,reason FROM productions LEFT JOIN media_checks USING(id) LEFT JOIN production_feedback USING(id) LEFT JOIN production_links ON child=id WHERE job=? ORDER BY productions.rowid DESC",
        (job,),
    )
    return {
        "options": options(row[0]),
        "items": [
            dict(zip([c[0] for c in cursor.description], r, strict=True))
            for r in cursor
        ],
    }


INTAKE = planner.INTAKE
CONFIRMATION = json.loads((planner.ROOT / "media_confirmation.json").read_text())


def plan(
    db, job, text, digest, size, caption="", mode="auto", priority="ask", cached=None
):
    scene = file_tools.context(db, job)
    if planner.match(text, CONFIRMATION["pause"]):
        raise ValueError("已暂停拟单。准备好后请重新说明制作需求。")
    if planner.match(text, CONFIRMATION["inquiry"]):
        raise ValueError("你是在咨询还是要申请制作？如需制作，请改为明确的制作要求。")
    rules = options(scene)
    version, candidate = release.route(db, job)
    if cached is None:
        usage = []
        try:
            if mode != "rules" and os.getenv("MEDIA_MODEL"):
                with model_gateway.admission(lambda: nullcontext(db), "media"):
                    choice, via = planner.classify(
                        text, mode, usage, candidate=candidate
                    )
            else:
                choice, via = planner.classify(text, mode, usage, candidate=candidate)
        except model_gateway.ModelError:
            if candidate and mode == "auto":
                release.incident(db, version, job)
            raise
        model = usage[-1]["model"] if usage else ""
    else:
        choice, via, model = cached
    goals = planner.resolve(choice, priority, rules)
    caption = caption.strip()
    if (
        "clip" in goals
        and not caption
        and planner.match(text, planner.POLICY["needs_copy"])
    ):
        raise ValueError("请把指定的短片文案填入文案框，每行一个镜头。")
    if "clip" in goals:
        if not caption:
            caption = next(
                (s["caption"] for s in INTAKE["suggestions"] if s["contains"] in text),
                INTAKE["defaults"][scene],
            )
        validate_caption(caption)
    elif caption:
        raise ValueError("仅处理图片时请清空短片文案")
    steps = [
        {
            "goal": k,
            "title": rules[k]["title"],
            "engine": rules[k]["engine"],
            "estimate_fen": rules[k]["estimate_fen"],
            "template": rules[k].get("templates", {}).get(scene),
            "source": "上一步成品" if i else "上传原图",
            "approval": "单独审批",
        }
        for i, k in enumerate(goals)
    ]
    preview = {
        "steps": steps,
        "release": version,
        "policy": planner.RELEASE["candidate" if candidate else "stable"],
        "choice": choice,
        "via": via,
        "model": model,
        "priority": priority,
        "mode": mode,
        "simulated": {
            k: planner.POLICY["simulated"][k]
            for k in ("color", "restore")
            if k in rules
        }
        if choice.startswith("enhance")
        else {},
        "caption": caption,
        "estimated_fen": sum(s["estimate_fen"] for s in steps)
        if all(s["estimate_fen"] is not None for s in steps)
        else None,
    }
    snapshot = json.dumps(
        [job, scene, governance.owner(), text, digest, size, preview], sort_keys=True
    )
    preview["revision"] = hashlib.sha256(snapshot.encode()).hexdigest()
    if cached is None:
        with db:
            db.execute("DELETE FROM media_previews WHERE expires<=?", (time.time(),))
            db.execute(
                "INSERT OR REPLACE INTO media_previews VALUES(?,?,?,?,?)",
                (preview["revision"], choice, via, model, time.time() + 900),
            )
    return preview


def validate_caption(caption):
    lines = caption.split("\n")
    if len(lines) > 3 or any(not x.strip() or len(x) > 14 for x in lines):
        raise ValueError("请填写 1 至 3 行文案，每行最多 14 字")


def confirm(db, job, revision, **payload):
    with db:
        db.execute("BEGIN IMMEDIATE")
        cached = db.execute(
            "SELECT choice,via,model FROM media_previews WHERE revision=? AND expires>?",
            (revision, time.time()),
        ).fetchone()
        if not cached:
            raise ValueError("预览已过期或已提交，请重新预览")
        preview = plan(db, job, cached=cached, **payload)
        if preview["revision"] != revision:
            raise ValueError("计划已变化，请重新预览")
        db.execute("DELETE FROM media_previews WHERE revision=?", (revision,))
        steps = preview["steps"]
        ids = []
        for step in steps:
            goal = step["goal"]
            parent = ids[0] if ids else None
            key = insert(
                db,
                job,
                goal,
                payload["digest"] if not parent else "",
                payload["size"] if not parent else 0,
                preview["caption"] if goal == "clip" else "",
                parent,
            )
            ids.append(key)
        db.executemany(
            "INSERT INTO media_origins VALUES(?,?,?)",
            [(key, preview["choice"], preview["release"]) for key in ids],
        )
        governance.log(
            db,
            "production_confirmed",
            policy=preview["policy"],
            release=preview["release"],
            job=job,
            revision=revision,
            items=ids,
            via=preview["via"],
            model=preview["model"],
            priority=preview["priority"],
        )
        return {"ids": ids}


def propagate(db, key, state, result=None):
    row = db.execute(
        "SELECT id,job FROM productions JOIN production_links ON child=id WHERE parent=? AND state IN ('waiting','pending','queued')",
        (key,),
    ).fetchone()
    if not row:
        return
    child, job = row
    if state == "done":
        digest = hashlib.sha256(result).hexdigest()
        db.execute(
            "UPDATE productions SET state='pending',digest=?,size=?,updated=? WHERE id=? AND state='waiting'",
            (digest, len(result), time.time(), child),
        )
        governance.log(
            db, "production_linked", job, production=child, parent=key, digest=digest
        )
    elif state in ("deleted", "failed", "uncertain", "rejected", "rework"):
        db.execute(
            "UPDATE productions SET state='blocked',source=NULL,updated=? WHERE id=?",
            (time.time(), child),
        )
        governance.log(
            db, "production_blocked", job, production=child, parent=key, reason=state
        )


def request(db, job, goal, digest, size, caption):
    with db:
        db.execute("BEGIN IMMEDIATE")
        return {"id": insert(db, job, goal, digest, size, caption)}


def insert(db, job, goal, digest, size, caption, parent=None):
    scene = file_tools.context(db, job)
    rule = options(scene).get(goal)
    if not rule:
        raise ValueError("该业务未开放此目标")
    caption = caption.strip()
    if rule["engine"] == "studio":
        validate_caption(caption)
    elif caption:
        raise ValueError("图片校正无需文案")
    if (
        db.execute("SELECT count(*) FROM productions WHERE job=?", (job,)).fetchone()[0]
        >= 20
    ):
        raise ValueError("每单最多 20 项制作申请")
    if (
        not parent
        and db.execute(
            "SELECT 1 FROM productions WHERE job=? AND goal=? AND digest=? AND caption=? AND state NOT IN ('rejected','failed','deleted','rework')",
            (job, goal, digest, caption),
        ).fetchone()
    ):
        raise ValueError("相同制作申请已存在")
    key = uuid.uuid4().hex
    db.execute(
        "INSERT INTO productions(id,job,goal,engine,template,caption,digest,size,price,state,updated) VALUES(?,?,?,?,?,?,?,?,?,'pending',?)",
        (
            key,
            job,
            goal,
            rule["engine"],
            rule.get("templates", {}).get(scene),
            caption,
            digest,
            size,
            rule["estimate_fen"],
            time.time(),
        ),
    )
    if parent:
        db.execute("INSERT INTO production_links VALUES(?,?)", (key, parent))
        db.execute("UPDATE productions SET state='waiting' WHERE id=?", (key,))
    governance.log(
        db, "production_requested", job, production=key, goal=goal, digest=digest
    )
    return key


def change(db, job, key, action, data=None):
    with db:
        db.execute("BEGIN IMMEDIATE")
        scene = file_tools.context(db, job, review=action in ("approve", "reject"))
        row = db.execute(
            "SELECT state,digest,size,goal,engine,template,price FROM productions WHERE job=? AND id=?",
            (job, key),
        ).fetchone()
        if not row:
            raise ValueError("未找到制作记录")
        state, digest, size, goal, engine, template, price = row
        raw = None
        if action == "delete" and state in (
            "done",
            "failed",
            "approved",
            "pending",
            "queued",
            "uncertain",
            "waiting",
            "rework",
        ):
            target = "deleted"
        elif action == "reject" and state == "pending":
            target = "rejected"
        else:
            rule = options(scene).get(goal)
            if not rule or (engine, template, price) != (
                rule["engine"],
                rule.get("templates", {}).get(scene),
                rule["estimate_fen"],
            ):
                raise ValueError("业务策略已变化，请重新申请")
            if state == "pending" and action == "approve":
                target = "approved"
                parent = db.execute(
                    "SELECT parent FROM production_links WHERE child=?", (key,)
                ).fetchone()
                if parent:
                    src = db.execute(
                        "SELECT artifact FROM productions WHERE job=? AND id=? AND state='done'",
                        (job, parent[0]),
                    ).fetchone()
                    if (
                        not src
                        or not src[0]
                        or len(src[0]) != size
                        or hashlib.sha256(src[0]).hexdigest() != digest
                    ):
                        raise ValueError("上游成品已变化")
                    raw = src[0]
                    target = "queued"
                    governance.log(
                        db,
                        "production_approved",
                        job,
                        production=key,
                        parent=parent[0],
                        digest=digest,
                    )
            elif state == "approved" and action == "submit":
                raw, fmt = media_probe.decode(data, False)
                if (
                    fmt != "png_pipe"
                    or len(raw) != size
                    or hashlib.sha256(raw).hexdigest() != digest
                ):
                    raise ValueError("请选择审批时的同一张 PNG")
                if raw[12:16] != b"IHDR" or not all(
                    0 < int.from_bytes(raw[i : i + 4], "big") <= 1024 for i in (16, 20)
                ):
                    raise ValueError("图片宽高各不超过 1024 像素")
                target = "queued"
            else:
                raise ValueError("状态已变化，请刷新")
        db.execute(
            "UPDATE productions SET state=?,updated=?,source=?,artifact=NULL WHERE id=?",
            (target, time.time(), raw, key),
        )
        propagate(db, key, target)
        governance.log(db, "production_" + target, job, production=key)
    return {"state": target}


def feedback(db, job, key, adopted):
    with db:
        db.execute("BEGIN IMMEDIATE")
        file_tools.context(db, job)
        if not db.execute(
            "SELECT 1 FROM productions WHERE job=? AND id=? AND state='done'",
            (job, key),
        ).fetchone():
            raise ValueError("请先完成制作")
        db.execute(
            "INSERT OR REPLACE INTO production_feedback VALUES(?,?)",
            (key, int(adopted)),
        )
        if not adopted:
            release.flag(db, job, key, "feedback")
        governance.log(db, "production_feedback", job, production=key, adopted=adopted)
    return {"adopted": adopted}


def summary(db):
    return {"text": model_policy.metrics(db), "media": media_metrics(db)}


def media_metrics(db):
    rows = db.execute(
        """SELECT engine,count(*),sum(artifact IS NOT NULL),sum(attempt),sum(completed),sum(completed*coalesce(price,0)),sum(completed*(price IS NULL)),sum(adopted IS 1),sum(adopted IS 0),sum(state='rework') FROM productions LEFT JOIN production_feedback USING(id) GROUP BY engine"""
    )
    return [
        dict(
            zip(
                (
                    "engine",
                    "requests",
                    "available",
                    "attempts",
                    "completed",
                    "estimated_fen",
                    "unpriced",
                    "adopted",
                    "rework",
                    "quality_holds",
                ),
                r,
                strict=True,
            )
        )
        for r in rows
    ]


def correction(db, job, revision, suggestion, **payload):
    with db:
        db.execute("BEGIN IMMEDIATE")
        cached = db.execute(
            "SELECT choice,via,model FROM media_previews WHERE revision=? AND expires>?",
            (revision, time.time()),
        ).fetchone()
        if (
            not cached
            or plan(db, job, cached=cached, **payload)["revision"] != revision
        ):
            raise ValueError("请重新预览后再纠正")
        if suggestion not in planner.POLICY["choices"] or suggestion == cached[0]:
            raise ValueError("请选择不同的预期动作")
        release.add(
            db, job, revision, "correction", cached[0], payload["text"], suggestion
        )
        db.execute("DELETE FROM media_previews WHERE revision=?", (revision,))
        governance.log(db, "media_correction", job, suggestion=suggestion)
    return {"saved": True}
