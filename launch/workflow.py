"""Business overrides may narrow channel policy, never relax it."""

import json
from pathlib import Path

DEFAULT = json.loads((Path(__file__).parents[1] / "business/workflow.json").read_text())


def validate(plan, cfg):
    if not isinstance(plan, dict) or plan.keys() != DEFAULT.keys():
        raise ValueError("流程字段不完整或包含未知步骤")
    if plan["order"] not in (["image", "title"], ["title", "image"]):
        raise ValueError("图片与标题各需出现一次")
    if type(plan["retouch"]) is not bool:
        raise ValueError("图片模式无效")
    if (
        type(plan["title_limit"]) is not int
        or not 1 <= plan["title_limit"] <= cfg["limit"]
    ):
        raise ValueError(f"标题长度须在 1 到 {cfg['limit']} 之间")
    words = plan["extra_bans"]
    if (
        not isinstance(words, list)
        or len(words) > 20
        or any(
            not isinstance(w, str) or not w.strip() or w != w.strip() or len(w) > 24
            for w in words
        )
    ):
        raise ValueError("最多添加 20 个限制词，每个 1 至 24 字")
    return dict(cfg, limit=plan["title_limit"], forbidden=cfg["forbidden"] + words)


def history(db):
    return [dict(revision=0, plan=DEFAULT, created="初始设置")] + [
        dict(revision=r["id"], plan=json.loads(r["plan"]), created=r["created"])
        for r in db.execute("SELECT * FROM workflows ORDER BY id")
    ]


def publish(db, base, plan, cfg):
    validate(plan, cfg)
    db.execute("BEGIN IMMEDIATE")
    latest = history(db)[-1]
    if base != latest["revision"]:
        raise ValueError("流程已更新，请刷新后重新编辑")
    if plan == latest["plan"]:
        raise ValueError("与当前版本相同")
    db.execute("INSERT INTO workflows(plan) VALUES (?)", (json.dumps(plan),))
    return history(db)
