"""Propose a bounded edit. Only an explicit owner response can start re-planning."""

import json
import re
from pathlib import Path

import decisions
import strategy
import triage

RULES = json.loads((Path(__file__).parent / "business/confirmation.json").read_text())


def suggest(scene, policy, text, config, additions=None):
    rules = RULES.get(scene)
    if not rules:
        return None
    stop = {"intent": "pause", "extras": []}
    prefixes = RULES["prefixes"]
    prefix = "(" + "|".join(map(re.escape, prefixes)) + ")"
    hits = []
    for typo, word in rules["typos"].items():
        for match in re.finditer(prefix + re.escape(typo), text):
            hits.append(("错字", *match.span(), prefixes[match[1]] + word))
    for phrase, word in (rules["negations"] | (additions or {})).items():
        for match in re.finditer(
            (r"并?" if phrase.startswith("不是") else "")
            + re.escape(phrase)
            + r"[，,]\s*(?=[^，,。；;\n]{0,32}(?:请|帮我)(?:现在)?"
            + re.escape(word)
            + ")",
            text,
        ):
            hits.append(("双重否定", *match.span(), ""))
    if not hits:
        return stop if any(w in text for w in RULES["ambiguous"]) else None
    if len(hits) != 1 or strategy.risk(text):
        return stop
    kind, start, end, replacement = hits[0]
    candidate = text[:start] + replacement + text[end:]
    if kind == "双重否定":
        candidate = text[:start] + text[end:].replace("请现在", "现在请", 1)
    rest = (
        decisions.without_forms(candidate, policy["required"])
        if policy.get("form_required")
        else candidate
    )
    vetoes = (
        RULES["ambiguous"]
        + config["pause"]
        + triage.DEFAULTS["uncertain"]
        + triage.DEFAULTS["cancel"]
        + triage.DEFAULTS["consult"]
        + decisions.INTAKE["unsupported"]
    )
    if any(w in rest for w in vetoes) or any(w in text for w in config["pause"]):
        return stop
    check = decisions.interpret(scene, policy, candidate)
    if check["intent"] != "request":
        return check if check.get("field") == "missing" else stop
    return {
        "intent": "ask",
        "field": "correction",
        "kind": kind,
        "candidate": candidate,
        "extras": check["extras"],
        "question": f"检测到{kind}，是否按以下内容重新办理？「{candidate}」",
    }
