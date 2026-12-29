"""Produce an immutable proposal, never write to a marketplace."""

import base64
import hashlib
import io
import json
import os
import sys
import time
from contextlib import closing
from functools import lru_cache
from pathlib import Path

from PIL import Image

from business.listing_rules import check, options
from runtime import infer

ROOT = Path(__file__).resolve().parents[1]
CFG = ROOT / "business/listings.json"
VIS = ROOT.parent / "jewelry-ai-retouch"
sys.path.extend([str(ROOT.parent / "enterprise-rag-eval"), str(VIS)])
import diffusion
import rag


def config():
    return json.loads(CFG.read_text())


def version(cfg):
    return hashlib.sha256(json.dumps(cfg, sort_keys=True).encode()).hexdigest()


def lookup(cfg, item):
    docs = []
    for i, r in enumerate(cfg["evidence"]):
        text = f"{r['sku']} 吊坠 材质 {r['material']} 表面工艺 {r['finish']}"
        docs.append(dict(id=str(i), text=text, url=r["source"]))
    if not docs:
        return [], []
    idx = rag.Index(":memory:")
    with closing(idx.db):
        idx.build(docs, os.getenv("LAUNCH_EMBED", ""))
        hits = idx.search(item["sku"] + " 吊坠 材质 表面工艺")["rerank"]
    # Do not let a truncated top-k hide a contradictory record.
    rows = [r for r in cfg["evidence"] if r["sku"] == item["sku"]]
    ranked = [cfg["evidence"][int(h["id"])] for h in hits]
    return rows, [r for r in ranked if r["sku"] == item["sku"]]


@lru_cache(maxsize=1)
def model():
    return diffusion.load(VIS)


def picture(x):
    buf = io.BytesIO()
    Image.fromarray((x * 255).round().byte().numpy()).save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode()


def run(cfg, sku):
    started = time.perf_counter()
    item = next((r for r in cfg["catalog"] if r["sku"] == sku), None)
    if not item:
        raise ValueError("货号不存在")
    rows, matched = lookup(cfg, item)
    draft = dict(
        sku=sku,
        name=item["name"],
        channel=cfg["channel"],
        version=version(cfg),
        sources=rows,
        engine=os.getenv("LAUNCH_EMBED") or "BM25 + 字词向量",
        reason=check(item, rows),
        copy_mode="未生成",
    )
    if not draft["reason"] and not matched:
        draft["reason"] = "未检索到同款，转人工"
    if not draft["reason"]:
        choices = options(cfg, item, matched[0])
        if not choices:
            draft["reason"] = "标题不符合渠道规则"
        else:
            x, _ = diffusion.sample(item["image"])
            out = diffusion.restore(model(), x[None])[0]
            llm = os.getenv("LAUNCH_MODEL")
            title = (
                infer(
                    llm,
                    "选择适合店铺展示的标题，只能原样选择一项。" + str(choices),
                    choices,
                )
                if llm
                else choices[0]
            )
            if title not in choices:
                raise ValueError("文案超出核准范围")
            draft.update(
                before=picture(x),
                after=picture(out),
                title=title,
                copy_mode=llm or "模板",
            )
    elapsed = time.perf_counter() - started
    draft.update(
        ms=round(elapsed * 1000, 1),
        estimate=round(elapsed * cfg["assumed_compute_per_hour"] / 3600, 7),
    )
    return draft
