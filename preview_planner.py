"""Choose a configured plan. The model cannot supply copy, permissions or tools."""

import json, os, re
from decimal import Decimal
from fastapi import HTTPException
import model_gateway
import project_scope


def estimate(rows, prices):
    total = Decimal(0)
    for r in rows:
        pair = prices.get(r["model"])
        if (
            not isinstance(pair, list)
            or len(pair) != 2
            or not all(type(rate) in (float, int) and 0 <= rate < 1e10 for rate in pair)
            or r["input"] is None
            or r["output"] is None
        ):
            return None
        total += (
            sum(
                Decimal(str(rate)) * count
                for rate, count in zip(pair, [r["input"], r["output"]])
            )
            / 1000000
        )
    return str(total)


class Uncertain(HTTPException):
    def __init__(self, profiles):
        super().__init__(
            422,
            dict(
                kind="confirm_purpose",
                choices=[
                    dict(title=t["title"], term=t["terms"][0])
                    for t in profiles.values()
                ],
            ),
        )


def confidence(p, clean, picked, rows):
    from pathlib import Path

    policy = json.loads(
        (Path(__file__).parent / "business/project_confidence.json").read_text()
    ).get(p.get("project"))
    if not policy or not rows:
        return False
    row = rows[-1]
    minimum = policy["minimum_gap"].get(row["model"])
    if minimum is None:
        return False
    gap = row.get("decision_gap")
    groups = p.get("routing", {}).get("quality", {}).get("groups", [])
    group = next(
        (g["label"] for g in groups if any(w in clean for w in g["terms"])), None
    )
    expected = policy["intent"].get(group)
    reason = "accept"
    if picked == "clarify":
        reason = "model_clarify"
    elif gap is None:
        reason = "missing_gap"
    elif gap < minimum:
        reason = "low_gap"
    elif expected and picked != expected:
        reason = "intent_conflict"
    trial = p.get("_trial")
    if (
        trial
        and trial["arm"] == "candidate"
        and reason == "low_gap"
        and gap >= 0
        and expected == picked
        and len([g for g in groups if any(w in clean for w in g["terms"])]) == 1
    ):
        reason = "trial_accept"
    row["gate"] = dict(
        result=reason,
        minimum=minimum,
        version=policy["version"],
        prediction=picked,
        evidence=expected,
    )
    if trial:
        row["gate"]["trial"] = trial
    return reason not in ("accept", "trial_accept")


def select(p, text, record=None, reserve=None):
    profiles = p.get("templates", {})
    if not profiles:
        if re.fullmatch(p["intent"], text.strip()):
            return dict(p, title="短片"), {"via": "legacy", "usage": []}
        raise HTTPException(422, "请核对商品与时长")
    clean = re.sub(r"[，。！、,！!\s]", "", text)
    project_scope.check_request(p.get("project"), clean)
    if not all(any(x in clean for x in group) for group in p["required"]) or re.search(
        p["exclude"], clean
    ):
        raise HTTPException(422, p["clarify"])
    if re.search(p.get("unsupported", r"(?!)"), clean) or re.search(
        p.get("stop_terms", r"(?!)"), clean
    ):
        raise HTTPException(422, p["clarify"])
    durations = re.findall(r"(\d+|[一二三四五六七八九十百]+)秒", clean)
    if any(t not in ("15", "十五") for t in durations):
        raise HTTPException(422, "目前仅支持 15 秒短片")
    matches = [k for k, v in profiles.items() if any(w in clean for w in v["terms"])]
    if len(matches) > 1:
        raise HTTPException(422, "请一次选择一个用途")
    alias = p.get("model", os.getenv("PREVIEW_MODEL", ""))
    rows = []
    picked = matches[0] if matches else None
    via = "rules"
    # A bare product + format carries no evidence of purpose.
    if not picked and re.fullmatch(p.get("bare_request", r"(?!)"), clean):
        raise HTTPException(422, p["clarify"])
    if (
        not picked
        and alias
        and p.get("intent_evidence")
        and not re.search(p["intent_evidence"], clean)
    ):
        raise HTTPException(422, p["clarify"])
    if not picked and alias:
        if alias == "auto":
            if not reserve:
                raise HTTPException(409, "自动路由需要项目额度")
            alias = reserve()
        prompt = json.dumps(
            {
                "task": "选择一个最贴合短片用途的模板，无法确定选 clarify",
                "templates": {k: v["title"] for k, v in profiles.items()},
                "request": text,
                "topic": p.get("topic", ""),
            },
            ensure_ascii=False,
        )
        try:
            picked = model_gateway.generate(alias, prompt, [*profiles, "clarify"], rows)
            via = "model"
            ask = confidence(p, clean, picked, rows)
            if record:
                record(rows, estimate(rows, p.get("prices", {})))
            if ask:
                raise Uncertain(profiles)
        except model_gateway.ModelError:
            raise HTTPException(
                503, "模型暂不可用。请明确用途后使用规则路径。"
            ) from None
    if picked not in profiles:
        raise HTTPException(422, p["clarify"])
    template = profiles[picked]
    if len(template["script"]) != 3 or not all(
        k in template["sources"] for k, i in template["script"]
    ):
        raise HTTPException(409, "请检查分镜配置")
    return template, dict(
        template=picked,
        via=via,
        usage=rows,
        estimated_cny=estimate(rows, p.get("prices", {})),
    )


def compose(t, refs):
    indexed = {r["id"]: r for r in refs}
    try:
        lines = [indexed[k]["quote"].split("｜")[i] for k, i in t["script"]]
        if any(not x.strip() or len(x) > 14 for x in lines):
            raise ValueError()
        return lines, [indexed[k] for k in t["sources"]]
    except (KeyError, IndexError, ValueError):
        raise HTTPException(409, "缺少授权依据或分镜字段无效，暂停制作") from None
