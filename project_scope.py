"""Conservative business rules for material missing from authorized sources."""

import json
from pathlib import Path
from fastapi import HTTPException

RULES = json.loads((Path(__file__).parent / "business/project_scope.json").read_text())


def check_request(project, text):
    if any(w in text for w in RULES.get(project, {}).get("unsupported", [])):
        raise HTTPException(422, "当前用途或资料范围不支持该需求，请核对后再提交")


def check_sources(project, refs):
    for pair in RULES.get(project, {}).get("opposites", []):
        if all(
            any(term in ref["quote"] for ref in refs for term in variants)
            for variants in pair
        ):
            raise HTTPException(409, "资料中的操作要求可能相反，请先核对原文")
