"""Per-project monthly routing credits and versioned acceptance checks."""

import time
from fastapi import HTTPException


def balance(db, p):
    period = time.strftime("%Y-%m", time.gmtime())
    used = db.execute(
        "SELECT COALESCE(SUM(units),0) AS used FROM credits WHERE period=?", (period,)
    ).fetchone()["used"]
    cap = p.get("routing", {}).get("monthly", 0)
    return dict(period=period, used=used, cap=cap, remaining=max(0, cap - used))


def choose(db, p, text, eligible, key):
    policy = p["routing"]
    budget = balance(db, p)
    prefer = policy["short"] if len(text) <= policy["cutoff"] else policy["long"]
    candidates = [k for k in policy["units"] if k in eligible]
    if not candidates:
        raise HTTPException(409, "请先登记项目的自动路由模型")
    for alias in sorted(candidates, key=lambda k: (k != prefer, policy["units"][k])):
        units = policy["units"][alias]
        if type(units) != int or units < 1:
            raise ValueError("invalid routing cost")
        if units <= budget["remaining"]:
            db.execute(
                "INSERT INTO credits VALUES(?,?,?,?)",
                (key, budget["period"], alias, units),
            )
            return alias
    raise HTTPException(429, "本月自动路由额度不足，请明确用途后使用规则路径")


def check(category, plan, policy, media, photo):
    import project_media, project_pipeline, preview_planner, hashlib

    if category == "video":
        try:
            project_media.validate("export", b"", media)
            return True, "视频规格与三个中点画面通过"
        except Exception:
            return False, "视频规格或抽帧检查失败"
    if category == "image":
        try:
            score = project_pipeline.sharpness(photo, policy["asset"])
            return score >= policy[
                "min_focus"
            ], f"原图清晰度 {score}，最低 {policy['min_focus']}"
        except (OSError, ValueError):
            return False, "图片与当前授权摘要不一致"
    current = {
        d["id"]: d
        for d in policy["documents"]
        if d["active"]
        and d["space"] == policy["space"]
        and d["project"] == policy["project"]
    }
    if category == "source":
        ok = all(
            r["id"] in current
            and current[r["id"]]["source"] == r["source"]
            and hashlib.sha256(current[r["id"]]["text"].encode()).hexdigest()
            == r["digest"]
            for r in plan["refs"]
        )
        return ok, "引用与现有资料一致" if ok else "来源、内容或授权已变化"
    profile = policy["templates"].get(plan["routing"]["template"])
    if not profile:
        return False, "用途已移除"
    try:
        lines, _ = preview_planner.compose(
            profile, [dict(id=k, quote=v["text"]) for k, v in current.items()]
        )
    except HTTPException:
        return False, "当前脚本缺少授权依据"
    return lines == plan["lines"], "脚本与当前模板一致" if lines == plan[
        "lines"
    ] else "脚本与当前模板有差异"
