"""Assistant releases share the project's transaction and authorization boundary."""

import json, time, uuid
from fastapi import HTTPException
import project_plugins, preview_planner


def revision(db):
    return db.execute("SELECT COALESCE(MAX(seq),0) AS n FROM releases").fetchone()["n"]


def base(p):
    import hashlib

    data = {
        k: v
        for k, v in p.items()
        if k not in ("assistants", "workflow_revision", "knowledge")
    }
    return hashlib.sha256(
        json.dumps(data, sort_keys=True, ensure_ascii=False).encode()
    ).hexdigest()


def compatible(db, p, rev):
    return (
        db.execute(
            "SELECT 1 FROM releases WHERE previous=? AND policy=?", (rev, base(p))
        ).fetchone()
        is not None
    )


def review(p, agent, profile, template, checks, via):
    return bool(
        (agent or {}).get("branches", {}).get(profile) == "review"
        or any(c["review"] for c in checks)
        or template["points"] >= p.get("review_at", 1001)
        or agent
        and (agent["review"] or agent.get("review_model") and via == "model")
    )


def dry_run(p, agent, docs):
    """Exercise the real script, reference and review logic without a model call."""
    results = []
    for profile in agent["profiles"]:
        t = p["templates"][profile]
        lines, refs = preview_planner.compose(
            t,
            [
                dict(id=d["id"], quote=d["text"])
                for d in docs
                if d["id"] in agent["sources"]
            ],
        )
        text = t["title"]
        project_plugins.run(p, "input", text)
        checks = project_plugins.run(p, "proposal", text, refs)
        draft = (
            "render" not in agent["tools"]
            or agent.get("branches", {}).get(profile) == "draft"
        )

        def action(via):
            if draft:
                return "只生成方案"
            return (
                "人工审批"
                if review(p, agent, profile, t, checks, via)
                else "确认后制作"
            )

        results.append(
            dict(
                title=text,
                lines=lines,
                rule=action("rules"),
                model=action("model") if agent["model"] else None,
            )
        )
    return results


def stage(db, actor, expected, name, config):
    key = uuid.uuid4().hex
    db.execute("DELETE FROM flow_drafts WHERE actor=?", (actor,))
    db.execute(
        "INSERT INTO flow_drafts VALUES(?,?,?,?,?)",
        (key, actor, expected, name, json.dumps(config, ensure_ascii=False)),
    )
    return key


def apply(db, p, previous, agents, actor, action):
    number = revision(db) + 1
    db.execute(
        "INSERT INTO releases VALUES(?,?,?,?,?,?,?)",
        (
            number,
            base(p),
            previous,
            json.dumps(p.get("assistants", {}), ensure_ascii=False),
            actor,
            action,
            time.time(),
        ),
    )
    db.execute("DELETE FROM assistants")
    for name, config in agents.items():
        db.execute(
            "INSERT INTO assistants VALUES(?,?)",
            (name, json.dumps(config, ensure_ascii=False, sort_keys=True)),
        )
    db.execute("DELETE FROM flow_drafts")
    return number


def history(db, p, actor):
    versions = [
        dict(
            seq=r["seq"],
            actor=r["actor"],
            action=r["action"],
            at=r["at"],
            can_restore=r["policy"] == base(p),
        )
        for r in db.execute(
            "SELECT seq,actor,action,at,policy FROM releases ORDER BY seq DESC LIMIT 30"
        )
    ]
    draft = db.execute("SELECT * FROM flow_drafts WHERE actor=?", (actor,)).fetchone()
    return dict(
        revision=revision(db),
        versions=versions,
        draft=dict(
            id=draft["id"],
            name=draft["name"],
            config=json.loads(draft["config"]),
            expected=draft["expected"],
        )
        if draft
        else None,
    )
