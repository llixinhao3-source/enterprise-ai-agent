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


def choose(db, p, text, eligible, key, trace=None):
    policy = p["routing"]
    budget = balance(db, p)
    prefer = policy["short"] if len(text) <= policy["cutoff"] else policy["long"]
    candidates = [k for k in policy["units"] if k in eligible]
    if not candidates:
        raise HTTPException(409, "请先登记项目的自动路由模型")
    if "quality" in policy:
        import model_gateway

        quality = policy["quality"]
        clean = "".join(text.split())
        group = next(
            (g for g in quality["groups"] if any(w in clean for w in g["terms"])), None
        )
        if not group or p.get("edition"):
            raise HTTPException(409, "当前用途或版本没有评测依据，请明确用途")
        routes = model_gateway.routes()
        candidates = [
            k
            for k in candidates
            if group["scores"].get(k, -1) >= quality["minimum"]
            and len(routes.get(k, [])) == 1
            and routes[k][0]["model"] == quality["models"].get(k)
        ]
        if not candidates:
            raise HTTPException(409, "没有符合项目质量门槛的已登记模型，请明确用途")
        candidates.sort(key=lambda k: (policy["units"][k], -group["scores"][k], k))
    else:
        candidates.sort(key=lambda k: (k != prefer, policy["units"][k]))
    for alias in candidates:
        units = policy["units"][alias]
        if type(units) != int or units < 1:
            raise ValueError("invalid routing cost")
        if units <= budget["remaining"]:
            db.execute(
                "INSERT INTO credits VALUES(?,?,?,?)",
                (key, budget["period"], alias, units),
            )
            if trace is not None:
                trace.update(alias=alias, units=units)
                if "quality" in policy:
                    trace.update(
                        group=group["label"],
                        score=group["scores"][alias],
                        minimum=quality["minimum"],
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


def operations(db):
    """Confirmed jobs only. Count the first submission once across retries."""
    from decimal import Decimal
    from statistics import median
    import json

    elapsed = []
    approved = []
    total = sent = done = 0
    for row in db.execute("""SELECT job,
      MIN(CASE WHEN event IN ('confirmed','submitted') THEN at END) AS start_at,
      MIN(CASE WHEN event='submitted' THEN at END) AS sent_at,
      MIN(CASE WHEN event IN ('approved','rejected') THEN at END) AS vote_at,
      MIN(CASE WHEN event='delivered' THEN at END) AS end_at
      FROM events WHERE event IN ('submitted','confirmed','approved','rejected','delivered')
      GROUP BY job"""):
        if row["start_at"] is None:
            continue
        total += 1
        if row["sent_at"] is not None:
            sent += 1
            if row["vote_at"] is not None:
                approved.append(row["vote_at"] - row["sent_at"])
        if row["end_at"] is not None:
            done += 1
            elapsed.append(row["end_at"] - row["start_at"])
    calls = unknown = 0
    amount = Decimal(0)
    by_model = {}
    for row in db.execute(
        "SELECT i.usage,i.estimate FROM inference i JOIN previews p ON i.key=p.id"
    ):
        for item in json.loads(row["usage"]):
            model = item["model"]
            by_model[model] = by_model.get(model, 0) + 1
            calls += 1
        if row["estimate"] is None:
            unknown += 1
        else:
            amount += Decimal(row["estimate"])
    return dict(
        confirmed=total,
        submitted=sent,
        delivered=done,
        review_rate=round(100 * sent / total, 1) if total else None,
        completion_rate=round(100 * done / total, 1) if total else None,
        median_seconds=round(median(elapsed), 2) if elapsed else None,
        approval_seconds=round(median(approved), 2) if approved else None,
        calls=calls,
        by_model=by_model,
        unpriced_plans=unknown,
        estimated_cny=str(amount) if calls and not unknown else None,
    )


def monthly_usage(db, p):
    """Count all auto reservations, including calls without a saved plan."""
    result = balance(db, p)
    rows = db.execute(
        """SELECT c.alias, SUM(c.units) AS units,COUNT(*) AS requests,
       SUM(CASE WHEN p.status='done' THEN 1 ELSE 0 END) AS delivered
       FROM credits c LEFT JOIN previews p ON p.id=c.job
       WHERE c.period=? GROUP BY c.alias ORDER BY c.alias""",
        (result["period"],),
    )
    models = [dict(row) for row in rows]
    delivered = sum(m["delivered"] for m in models)
    return dict(
        result,
        title=p.get("title", p["project"]),
        models=models,
        delivered=delivered,
        units_per_delivery=round(result["used"] / delivered, 2) if delivered else None,
        warning=result["used"] * 5 >= 4 * result["cap"] if result["cap"] else True,
    )


def benchmark(path):
    import csv

    with path.open() as f:
        rows = list(csv.DictReader(f, delimiter="\t"))

    def report(group):
        scores = []
        for k in ("rules", "planner", "semantic"):
            scores.append(
                dict(
                    route=k,
                    raw_correct=sum(
                        x.get(k + "_raw", x[k]) == x["expected"] for x in group
                    ),
                    raw_wrong=sum(
                        x.get(k + "_raw", x[k]) not in ("clarify", x["expected"])
                        for x in group
                    ),
                    wrong=sum(x[k] not in ("clarify", x["expected"]) for x in group),
                    withheld=sum(
                        x[k] == "clarify" and x["expected"] != "clarify" for x in group
                    ),
                    correct=sum(x[k] == x["expected"] for x in group),
                    calls=sum(int(x.get(k + "_calls", 0)) for x in group),
                    false_accept=sum(
                        x["expected"] == "clarify" and x[k] != "clarify" for x in group
                    ),
                )
            )
        return dict(
            total=len(group),
            negative=sum(x["expected"] == "clarify" for x in group),
            scores=scores,
        )

    return dict(
        overall=report(rows),
        projects={
            k: report([x for x in rows if x["project"] == k])
            for k in sorted({x["project"] for x in rows})
        },
    )
