"""Cross-project checks run only from the trusted, pinned adapter directory."""

from functools import lru_cache
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
import os
from fastapi import HTTPException
import project_scope


@lru_cache(maxsize=4)
def adapter(root, name):
    file = (
        Path(root)
        / {
            "evidence": "enterprise-rag-eval/project_evidence.py",
            "shots": "ai-video-studio/shot_review.py",
        }[name]
    )
    if not file.is_file():
        raise HTTPException(503, "缺少 V17 适配器，请核对项目目录")
    spec = spec_from_file_location("preview_" + name, file)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def procedures(project, refs):
    if project_scope.RULES.get(project, {}).get("procedure_check"):
        if adapter(os.environ["PREVIEW_LABS"], "evidence").conflicts(refs):
            raise HTTPException(409, "操作要求可能相反，请核对对象和动作后再提交")


def evidence(p, docs, refs, script, lines):
    lab = adapter(os.environ["PREVIEW_LABS"], "evidence")
    try:
        report = lab.audit(p["space"], p["project"], docs, refs, script, lines)
    except ValueError as exc:
        raise HTTPException(409, "分镜引用未通过核验，请核对原文") from exc
    procedures(p["project"], refs)
    return report


def video(path, receipt):
    result = adapter(os.environ["PREVIEW_LABS"], "shots").review(
        path, fade=receipt.get("effect") == "fade"
    )
    if result["sha256"] != receipt["sha256"] or not result["ok"]:
        raise HTTPException(409, "成片存在异常镜头，请复核后重试")
    receipt["shot_review"] = result
