"""Optional role keys for a local REST deployment."""

import os
from secrets import compare_digest
from fastapi import HTTPException, Header


def role(authorization: str = Header(default="")):
    keys = {
        r: os.getenv("WORKFLOW_" + r.upper(), "")
        for r in ("submitter", "reviewer", "admin")
    }
    if not any("WORKFLOW_" + r.upper() in os.environ for r in keys):
        return "demo"
    if (
        not all(
            k and k.isascii() and k.isprintable() and k.strip() == k
            for k in keys.values()
        )
        or len(set(keys.values())) != 3
    ):
        raise HTTPException(503, "请配置三个不同的角色密钥")
    for r, k in keys.items():
        if compare_digest(authorization.encode(), ("Bearer " + k).encode()):
            return r
    raise HTTPException(401, "请提供角色密钥")


def require(actor, expected):
    if actor not in ("demo", expected):
        raise HTTPException(403, "当前角色无此权限")
