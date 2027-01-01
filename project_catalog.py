"""The request may choose only a pre-registered project in its named workspace."""

import json, os
from contextvars import ContextVar
from pathlib import Path
from fastapi import HTTPException, Header
import workspace, governance

ROOT = Path(__file__).resolve().parent
selected = ContextVar("selected_project", default="")


def catalog():
    default = json.loads(
        Path(
            os.getenv("PREVIEW_POLICY", ROOT / "business/preview_project.json")
        ).read_text()
    )
    entries = [default]
    if directory := os.getenv("PREVIEW_PROJECTS"):
        entries.extend(
            json.loads(path.read_text())
            for path in sorted(Path(directory).glob("*.json"))
        )
    if len({p["project"] for p in entries}) != len(entries):
        raise ValueError("duplicate project")
    return entries


async def choose(x_project: str = Header(default="")):
    token = selected.set(x_project)
    try:
        yield
    finally:
        selected.reset(token)


def current():
    name = selected.get()
    rows = catalog()
    if not name:
        return rows[0]
    for p in rows:
        if name == p["project"] and workspace.scope.get() == p["space"]:
            return p
    raise HTTPException(403, "项目不在当前部门")


def visible():
    name, role = governance.identity.get()
    return [
        dict(
            id=p["project"],
            title=p.get("title", p["project"]),
            brand=p.get("brand", ""),
            brief=p["brief"],
        )
        for p in catalog()
        if name
        and p["space"] == workspace.scope.get()
        and p["active"]
        and (
            role == "admin"
            or name
            in p.get(
                {"reviewer": "reviewers", "submitter": "members"}.get(role, ""), []
            )
        )
    ]


def files():
    p = current()
    if filename := p.get("image"):
        root = Path(
            os.environ.get("PREVIEW_ASSETS", Path(os.environ["PREVIEW_IMAGE"]).parent)
        ).resolve()
        image = (root / filename).resolve()
        if not image.is_relative_to(root):
            raise ValueError("asset outside catalog")
        return image, image
    image = Path(os.environ["PREVIEW_IMAGE"]).resolve()
    return image, Path(os.getenv("PREVIEW_REFERENCE", str(image))).resolve()
