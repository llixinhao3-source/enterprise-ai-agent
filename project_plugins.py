"""Trusted planning checks. Project files select names, never executable paths."""

import unicodedata
from fastapi import HTTPException

REGISTRY = {}


def register(name, phase):
    def add(fn):
        if name in REGISTRY or phase not in ("input", "proposal"):
            raise ValueError(name)
        REGISTRY[name] = (phase, fn)
        return fn

    return add


def normalize(text):
    return "".join(unicodedata.normalize("NFKC", text).casefold().split())


@register("exclude", "input")
def exclude(items, reason, text, refs):
    if any(normalize(term) in text for term in items):
        raise HTTPException(422, reason)
    return False


@register("evidence", "proposal")
def evidence(items, reason, text, refs):
    if not set(items).issubset({r["id"] for r in refs}):
        raise HTTPException(409, reason)
    return False


@register("review", "proposal")
def review(items, reason, text, refs):
    return any(term == "*" or normalize(term) in text for term in items)


def run(project, phase, text, refs=()):
    rows = project.get("checks", [])
    bad = HTTPException(409, "项目检查配置无效，请联系管理员")
    if not isinstance(rows, list):
        raise bad
    seen = set()
    result = []
    for row in rows:
        if not isinstance(row, dict) or set(row) != {"name", "items", "reason"}:
            raise bad
        name, items, reason = row["name"], row["items"], row["reason"]
        if (
            not isinstance(name, str)
            or name not in REGISTRY
            or name in seen
            or not isinstance(items, list)
            or not items
            or not all(isinstance(v, str) and normalize(v) for v in [reason, *items])
        ):
            raise bad
        seen.add(name)
        stage, fn = REGISTRY[name]
        if phase == stage:
            required = fn(items, reason, normalize(text), refs)
            result.append(dict(name=name, review=required, reason=reason))
    return result
