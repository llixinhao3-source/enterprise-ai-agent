"""Department-scoped aliases for validated, immutable workflow versions."""

import governance
import handover
import workspace


def register(db, scene, name, revision, expected, enabled):
    name = name.strip()
    if not governance.owner() or not workspace.scope.get():
        raise ValueError("请连接具名部门管理员")
    if scene not in handover.TEMPLATES or not name or not name.isprintable():
        raise ValueError("请填写有效的助手名称和业务场景")
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute(
            "SELECT generation FROM registered_agents WHERE scene=?", (scene,)
        ).fetchone()
        if (row[0] if row else 0) != expected:
            raise ValueError("助手版本已更新，请刷新")
        config = workspace.get(db, scene, revision)
        if not config.get("delivery"):
            raise ValueError("只能绑定已通过交付检查的版本")
        if enabled:
            check = handover.inspect(db, scene, config["extra"], **config["delivery"])
            if check["blockers"]:
                raise ValueError("；".join(check["blockers"]))
        db.execute(
            "INSERT OR REPLACE INTO registered_agents VALUES(?,?,?,?,?)",
            (scene, name, revision, expected + 1, int(enabled)),
        )
        governance.log(
            db,
            "agent_registered" if enabled else "agent_hidden",
            scene=scene,
            revision=revision,
            generation=expected + 1,
        )
    return {"generation": expected + 1}


def catalog(db, actor):
    result = []
    for scene, name, revision, generation, enabled in db.execute(
        "SELECT scene,name,revision,generation,enabled FROM registered_agents ORDER BY scene"
    ):
        config = workspace.get(db, scene, revision)
        approvals = config["delivery"]["approvals"]
        blockers, eligible = handover.readiness(db, scene, config["extra"], approvals)
        if actor != "admin" and (
            actor != "submitter"
            or not enabled
            or blockers
            or governance.owner() not in eligible
        ):
            continue
        result.append(
            {
                "scene": scene,
                "name": name,
                "revision": revision,
                "generation": generation,
                "enabled": bool(enabled),
                "approvals": approvals,
                "example": handover.TEMPLATES[scene]["request"],
                "tools": [handover.SCENES[scene]["tool"], *config["extra"]],
                "blockers": blockers,
            }
        )
    return result
