"""Compare approved planner routes at a fixed workload. Never change the complex tier."""

import json
import os
from decimal import Decimal
from pathlib import Path

import model_gateway
import model_policy

RULES = json.loads((Path(__file__).parent / "business/dispatch.json").read_text())


def quote(alias, workload, routes, prices):
    chain = routes.get(alias, [])
    model = chain[0]["model"] if chain else None
    rate = prices.get(model)
    cost = None
    if rate:
        cost = sum(Decimal(rate[k]) * n for k, n in workload.items()) / 1000000
    return {
        "alias": alias,
        "model": model,
        "single": len(chain) == 1,
        "cny": format(cost, "f") if cost is not None else None,
    }


def choose(config, scene, decision):
    tier = decision["tier"]
    workload = RULES[tier]
    routes, prices = model_gateway.routes(), model_policy.rates()
    regular, advanced = [
        quote(config[k], workload, routes, prices) for k in ("simple", "complex_route")
    ]
    chosen = regular
    if tier == "complex_route":
        chosen, reason = advanced, "复杂任务保留指定路由"
    elif scene not in os.getenv("PLANNER_COST_SCENES", "").split(","):
        reason = "场景未开启择价"
    elif not all(r["single"] for r in (regular, advanced)):
        reason = "路由缺失或含备用模型，保留原策略"
    elif any(r["cny"] is None for r in (regular, advanced)):
        reason = "价格不全，保留原策略"
    elif Decimal(advanced["cny"]) < Decimal(regular["cny"]):
        chosen, reason = advanced, "同等用量下，复杂路由估价更低"
    else:
        reason = "常规路由估价更低或相同"
    return {
        "alias": chosen["alias"],
        "workload": workload,
        "reason": reason,
        "regular": regular,
        "advanced": advanced,
    }


def preview(scene, text, config, resources, health):
    _, decision = model_policy.select(config, scene, text, [], None, "")
    plan = choose(config, scene, decision)
    department = resources["policies"]["*"]
    budget = resources["budget"]
    blocked = {
        r["alias"]
        for r in health["routes"]
        if r["stage"] == "selector"
        and (
            r["state"] in ("open", "probe")
            or r["last_minute"] >= health["policy"]["requests_per_minute"]
        )
    }
    target = plan["alias"]
    status = "可尝试调用"
    if "selector" not in department["stages"]:
        status, target = "部门未开放规划权限", None
    elif department["cap"] is not None and department["used"] >= department["cap"]:
        status, target = "部门次数已用完", None
    elif budget["enabled"] and not budget["can_start"]:
        status, target = "余额不足以预留", None
    elif target in blocked:
        other = config["complex_route"]
        if (
            os.getenv("INFERENCE_ESCALATE_SIMPLE") == "1"
            and decision["tier"] == "simple"
            and other not in blocked
            and plan["advanced"]["model"]
        ):
            status, target = "首选受限，尝试升级", other
        else:
            status, target = "路由受限，暂停调用", None
    return dict(
        **plan,
        scene=scene,
        text=text,
        reasons=decision["reasons"],
        status=status,
        target=target,
        balance=budget.get("remaining_cny"),
        reserve=budget.get("reserve_cny"),
    )


def report(db, resources, health):
    rows = []
    for scene, text in RULES["examples"]:
        config = model_policy.current(db, scene)
        if config["simple"]:
            try:
                rows.append(preview(scene, text, config, resources, health))
            except model_gateway.ModelError:
                rows.append(
                    {
                        "scene": scene,
                        "text": text,
                        "error": "指定路由已移除，请更新策略",
                    }
                )
    return rows
