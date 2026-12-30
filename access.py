"""Optional role keys for a local REST deployment."""

import json
import os
import re
from secrets import compare_digest

from fastapi import Header, HTTPException

import governance
import workspace


async def role(authorization: str = Header(default="")):
    workspace.scope.set("")
    governance.identity.set(("", "demo"))
    if "WORKFLOW_MEMBERS" in os.environ:
        try:
            spaces = json.loads(os.environ["WORKFLOW_MEMBERS"])
            known = set()
            match = None
            for space, members in spaces.items():
                if (
                    not re.fullmatch(r"[a-z0-9_-]{1,40}\.[a-z0-9_-]{1,40}", space)
                    or not members
                ):
                    raise ValueError()
                for member, keys in members.items():
                    if not re.fullmatch(r"[a-z0-9_-]{1,48}", member) or not keys:
                        raise ValueError()
                    for position, key in keys.items():
                        if (
                            position not in {"admin", "reviewer", "submitter"}
                            or not isinstance(key, str)
                            or not key
                            or not key.isascii()
                            or not key.isprintable()
                            or key.strip() != key
                            or key in known
                        ):
                            raise ValueError()
                        known.add(key)
                        if compare_digest(
                            authorization.encode(), ("Bearer " + key).encode()
                        ):
                            match = (space, member, position)
            if not known:
                raise ValueError()
        except (ValueError, TypeError, AttributeError):
            raise HTTPException(503, "成员配置错误") from None
        if not match:
            raise HTTPException(401, "请提供成员角色密钥")
        workspace.scope.set(match[0])
        governance.identity.set(match[1:])
        return match[2]
    if "WORKFLOW_SPACES" in os.environ:
        try:
            spaces = json.loads(os.environ["WORKFLOW_SPACES"])
            known = set()
            selected = None
            for name, roles in spaces.items():
                if not re.fullmatch(r"[a-z0-9_-]{1,40}\.[a-z0-9_-]{1,40}", name) or set(
                    roles
                ) != {"submitter", "reviewer", "admin"}:
                    raise ValueError()
                for r, key in roles.items():
                    if (
                        not isinstance(key, str)
                        or not key.strip()
                        or key in known
                        or not key.isascii()
                        or not key.isprintable()
                        or key != key.strip()
                    ):
                        raise ValueError()
                    known.add(key)
                    if compare_digest(
                        authorization.encode(), ("Bearer " + key).encode()
                    ):
                        selected = (name, r)
            if not known:
                raise ValueError()
        except (ValueError, TypeError, AttributeError):
            raise HTTPException(503, "工作空间配置错误")
        if not selected:
            raise HTTPException(401, "请提供部门角色密钥")
        workspace.scope.set(selected[0])
        governance.identity.set(("", selected[1]))
        return selected[1]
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
            governance.identity.set(("", r))
            return r
    raise HTTPException(401, "请提供角色密钥")


def require(actor, expected):
    if actor not in ("demo", expected):
        raise HTTPException(403, "当前角色无此权限")
