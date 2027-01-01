"""Paired isolated API replay. No live release changes."""

import hashlib
import json
import os
import sys
import unicodedata
from pathlib import Path
from unittest.mock import patch

import model_checks
import planning
import verify_reliability as lab
from verify_inference import CASES, PRICES, experiment

ROOT = Path(__file__).parent
NEW = json.loads((ROOT / "experiments/regression/holdout.json").read_text())
FIXED = json.loads((ROOT / "business/plan_cases.json").read_text())


def key(text):
    return "".join(
        c for c in unicodedata.normalize("NFKC", text).casefold() if c.isalnum()
    )


def check(rows):
    seen = {key(r[1]) for r in CASES + FIXED}
    for scene, text, expected in rows:
        lab.require(key(text) and key(text) not in seen, "duplicate")
        seen.add(key(text))
        lab.require(expected is None or bool(expected), "invalid target")
    for scene in {r[0] for r in CASES}:
        for positive in (True, False):
            lab.require(
                any(r[0] == scene and bool(r[2]) == positive for r in rows),
                "missing coverage",
            )


def stage(r):
    if "error" in r:
        return "请求失败"
    if r["status"] == "pending":
        return "送审"
    if r["choice"] == "暂停":
        return "模型暂停"
    if r["audited"] is False:
        return "审核拦截"
    return "前置拦截"


def compare(rows):
    paired = []
    for a, b in rows:
        lab.require(
            a["case"] == b["case"] and a["expected"] == b["expected"], "not paired"
        )
        paired.append(
            "修复" if b["correct"] else "仍错" if not a["correct"] else "退步"
        )
        if a["correct"] and b["correct"]:
            paired[-1] = "保持"
    return paired


def run():
    check(NEW)
    versions = model_checks.identities(PRICES)
    results = {}
    for group, cases, order in [
        ("original", CASES, ("v1", "v3")),
        ("holdout", NEW, ("v3", "v1")),
    ]:
        runs = {}
        for version in order:
            # The API uses v1 for adaptive routing. Only swap its text in this disposable process.
            setup = f'import service\nservice.ROUTED_PROMPT="{version}"\n'
            with (
                patch.object(lab, "BOOT", setup + lab.BOOT),
                patch.dict(os.environ, INFERENCE_ESCALATE_SIMPLE="0"),
            ):
                result = experiment("adaptive", 2, cases, diagnostic=True)
            for row in result["rows"]:
                if row.get("usage"):
                    lab.require(row["prompt"] == version, "unexpected selector version")
                row["stage"] = stage(row)
            runs[version] = result
            print(group, version, file=sys.stderr, flush=True)
        pairs = compare(zip(runs["v1"]["rows"], runs["v3"]["rows"], strict=True))
        results[group] = {"cases": cases, "runs": runs, "changes": pairs}
    lab.require(versions == model_checks.identities(PRICES), "models changed")
    return {
        "models": {k: v.removeprefix("sha256:")[:12] for k, v in versions.items()},
        "prompts": {
            k: hashlib.sha256(planning.PROMPTS[k].encode()).hexdigest()[:12]
            for k in ("v1", "v3")
        },
        "groups": results,
    }


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
