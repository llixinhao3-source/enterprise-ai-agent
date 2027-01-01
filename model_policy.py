"""Per-department planner selection. Business thresholds are independent of model IDs."""

import json
import os
import re
from decimal import Decimal
from pathlib import Path

import governance
import model_gateway

RULES = json.loads((Path(__file__).parent / "business/model_routing.json").read_text())
SCHEMA = """
CREATE TABLE IF NOT EXISTS planner_policy(
 scenario TEXT PRIMARY KEY, revision INTEGER, simple TEXT, complex_route TEXT);
"""


def rates():
    try:
        config = json.loads(os.getenv("MODEL_PRICES") or "{}")
        if not isinstance(config, dict):
            raise TypeError()
        for model, r in config.items():
            if (
                not model.strip()
                or not isinstance(r, dict)
                or set(r) != {"input", "output"}
                or not all(
                    isinstance(v, str)
                    and re.fullmatch(r"[0-9]{1,8}(?:\.[0-9]{1,6})?", v)
                    for v in r.values()
                )
            ):
                raise ValueError()
        return config
    except (ValueError, TypeError) as exc:
        raise ValueError(
            "请检查 MODEL_PRICES，每百万 Token 单价使用非负十进制字符串"
        ) from exc


def current(db, scenario):
    row = db.execute(
        "SELECT revision,simple,complex_route FROM planner_policy WHERE scenario=?",
        (scenario,),
    ).fetchone()
    revision, simple, complex_route = row or (0, "", "")
    return {"revision": revision, "simple": simple, "complex_route": complex_route}


def save(db, scenario, expected, simple, complex_route):
    if simple or complex_route:
        routes = model_gateway.routes()
        if (
            not simple
            or not complex_route
            or simple not in routes
            or complex_route not in routes
        ):
            raise ValueError("请选择两条已登记的模型路由，或同时清空")
    with db:
        db.execute("BEGIN IMMEDIATE")
        import canary
        import improvement

        canary.idle(db, scenario)
        if improvement.active(db, scenario)["revision"]:
            row = db.execute(
                "SELECT body FROM planner_releases WHERE scene=? ORDER BY revision DESC LIMIT 1",
                (scenario,),
            ).fetchone()
            if json.loads(row[0])["action"] == "promote":
                raise ValueError("请先回滚已发布的规划版本，再修改路由")
        if current(db, scenario)["revision"] != expected:
            raise ValueError("策略已变化，请刷新")
        db.execute(
            "INSERT OR REPLACE INTO planner_policy VALUES(?,?,?,?)",
            (scenario, expected + 1, simple, complex_route),
        )
        governance.log(
            db,
            "planner_policy",
            scenario=scenario,
            revision=expected + 1,
            simple=simple,
            complex_route=complex_route,
        )
        return current(db, scenario)


def select(config, scenario, text, extras, dialogue, default):
    if not config["simple"]:
        return default, None
    rules = RULES["defaults"] | RULES["scenarios"].get(scenario, {})
    reasons = []
    if rules["dialogue"] and dialogue:
        reasons.append("补充对话")
    if len(extras) >= rules["min_extras"]:
        reasons.append("多步骤")
    if len(text.strip()) >= rules["min_chars"]:
        reasons.append("长请求")
    if any(t in text for t in rules.get("terms", [])):
        reasons.append("场景关注词")
    tier = "complex_route" if reasons else "simple"
    alias = config[tier]
    if alias not in model_gateway.routes():
        raise model_gateway.ModelError("选中的模型路由已移除，请更新策略")
    return alias, {
        "revision": config["revision"],
        "tier": tier,
        "alias": alias,
        "reasons": reasons or ["常规请求"],
    }


def metrics(db):
    # Only include selector calls with a persisted proposal, never the separate reviewer.
    groups = {}
    for (payload,) in db.execute(
        "SELECT payload FROM context ORDER BY job DESC LIMIT 500"
    ):
        ctx = json.loads(payload) or {}
        for stage in (ctx.get("trace") or {}).get("stages", []):
            if stage["stage"] != "selector":
                continue
            for u in stage.get("usage", []):
                name = u["model"]
                g = groups.setdefault(
                    name,
                    {
                        "calls": 0,
                        "fallbacks": 0,
                        "input": 0,
                        "output": 0,
                        "missing_tokens": 0,
                        "unpriced": 0,
                        "cny": Decimal(0),
                        "elapsed": 0,
                    },
                )
                g["calls"] += 1
                g["fallbacks"] += bool(u.get("refused"))
                g["elapsed"] += stage["ms"]
                for k in ("input", "output"):
                    g[k] += u.get(k) or 0
                g["missing_tokens"] += any(
                    u.get(k) is None for k in ("input", "output")
                )
                if u.get("estimated_cny") is None:
                    g["unpriced"] += 1
                else:
                    g["cny"] += Decimal(u["estimated_cny"])
    for g in groups.values():
        g["mean_ms"] = round(g.pop("elapsed") / g["calls"], 2)
        g["cny"] = format(g["cny"], "f")
    return groups
