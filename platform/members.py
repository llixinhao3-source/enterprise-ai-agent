"""Offline membership administration. Redirect generated JSON to a private file."""

import argparse
import json
import os
import re
import secrets

parser = argparse.ArgumentParser()
parser.add_argument("command", choices=["example", "grant", "revoke"])
parser.add_argument("department", nargs="?")
parser.add_argument("member", nargs="?")
parser.add_argument("role", nargs="?", choices=["submitter", "reviewer", "admin"])
args = parser.parse_args()
if args.command == "example":
    data = {
        space: {
            name: {r: secrets.token_hex(24) for r in roles}
            for name, roles in {
                "alice": ["submitter", "reviewer"],
                "bob": ["reviewer"],
                "lead": ["admin"],
                "sam": ["submitter"],
            }.items()
        }
        for space in ("demo.ops", "demo.hr")
    }
else:
    data = json.loads(os.environ["WORKFLOW_MEMBERS"])
    d, m, r = args.department, args.member, args.role
    if (
        not r
        or not re.fullmatch(r"[a-z0-9_-]{1,40}\.[a-z0-9_-]{1,40}", d)
        or not re.fullmatch(r"[a-z0-9_-]{1,48}", m)
    ):
        parser.error("需要 组织.部门 成员 岗位")
    if args.command == "grant":
        data.setdefault(d, {}).setdefault(m, {}).setdefault(r, secrets.token_hex(24))
    else:
        if r not in data.get(d, {}).get(m, {}):
            parser.error("成员没有该岗位")
        del data[d][m][r]
        if not data[d][m]:
            del data[d][m]
        if not data[d]:
            del data[d]
        if not data:
            parser.error("请保留至少一名成员")
print(json.dumps(data, separators=(",", ":")))
