"""Immutable revisions of registered sources, scoped to the current project."""

import hashlib, json, time
from collections import Counter
from fastapi import HTTPException
from pydantic import BaseModel, Field
from typing import Literal
import preview_planner
import project_scope, project_acceptance


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


class Edit(BaseModel, extra="forbid"):
    document: str
    expected: int = Field(ge=0)
    action: Literal["publish", "withdraw"]
    text: str = Field(default="", max_length=4000)
    expires: float | None = Field(default=None, allow_inf_nan=False)
    confirmation: str = ""


def load(db, base):
    rows = db.execute(
        """SELECT d.* FROM knowledge d JOIN
        (SELECT doc,MAX(rev) AS current_rev FROM knowledge WHERE base=? GROUP BY doc) a
        ON d.doc=a.doc AND d.rev=a.current_rev WHERE d.base=?""",
        (base, base),
    )
    return {r["doc"]: dict(r) for r in rows}


def registered(p):
    return {
        d["id"]: d
        for d in p["documents"]
        if d["active"] and d["space"] == p["space"] and d["project"] == p["project"]
    }


def state(row):
    if row.get("action") == "withdraw":
        return "withdrawn"
    if row.get("expires") is not None and row["expires"] <= time.time():
        return "expired"
    return "active"


def active(p):
    for key, d in registered(p).items():
        row = p.get("knowledge", {}).get(key, {})
        if state(row) == "active":
            yield dict(d, text=row.get("body", d["text"]))


def valid(p, plan):
    docs = {d["id"]: d for d in active(p)}
    return all(
        r["id"] in docs
        and r["digest"] == sha(docs[r["id"]]["text"])
        and r.get("revision", 0)
        == p.get("knowledge", {}).get(r["id"], {}).get("rev", 0)
        for r in plan.get("refs", [])
    )


def require(p, plan):
    if not valid(p, plan):
        raise HTTPException(409, "引用资料已更新、过期或撤回，请重新核对方案")


def inventory(db, p, base):
    items = []
    for key, d in registered(p).items():
        r = p.get("knowledge", {}).get(key, {})
        history = [
            dict(x)
            for x in db.execute(
                "SELECT rev,action,actor,at,expires,digest FROM knowledge WHERE base=? AND doc=? ORDER BY rev DESC LIMIT 20",
                (base, key),
            )
        ]
        history.append(dict(rev=0, action="initial", digest=sha(d["text"])))
        items.append(
            dict(
                id=key,
                source=d["source"],
                state=state(r),
                revision=r.get("rev", 0),
                expires=r.get("expires"),
                history=history,
                text=r.get("body", d["text"]) if state(r) == "active" else "",
            )
        )
    return items


def change(db, p, base, actor, edit, apply):
    key = edit.document
    docs = registered(p)
    if key not in docs:
        raise HTTPException(403, "资料未授权")
    row = p.get("knowledge", {}).get(key, {})
    if row.get("rev", 0) != edit.expected:
        raise HTTPException(409, "资料版本已变化，请刷新")
    if state(row) == "withdrawn":
        raise HTTPException(409, "资料已撤回，不能在此恢复")
    text = edit.text.strip() if edit.action == "publish" else ""
    expires = edit.expires if text else None
    affected = [t for t in p["templates"].values() if key in t["sources"]]
    if edit.action == "publish":
        if not text or any(not part.strip() for part in text.split("｜")):
            raise HTTPException(422, "请补全资料段落")
        if expires is not None and not time.time() < expires < 253402300800:
            raise HTTPException(422, "有效期必须晚于当前时间")
        if text == row.get("body", docs[key]["text"]) and expires == row.get("expires"):
            raise HTTPException(409, "内容和有效期均未变化")
        refs = [
            dict(id=d["id"], quote=d["text"]) for d in active(p) if d["id"] != key
        ] + [dict(id=key, quote=text)]
        # Compare explicit project-level fields only. Ordinary prose is not a field.
        project_scope.check_sources(p["project"], refs)
        project_acceptance.procedures(p["project"], refs)
        facts = {}
        for ref in refs:
            for part in ref["quote"].split("｜"):
                field, sep, value = part.partition("＝")
                if not sep:
                    continue
                field = field.strip()
                value = value.strip()
                if not field or not value:
                    raise HTTPException(422, "请补全字段和值")
                if field in facts and facts[field] != value:
                    raise HTTPException(409, "同一项目的资料字段存在冲突：" + field)
                facts[field] = value
        for t in affected:
            preview_planner.compose(t, refs)
    jobs = []
    for x in db.execute("SELECT id,plan,status FROM previews ORDER BY id"):
        plan = json.loads(x["plan"])
        if any(
            r["id"] == key and r.get("revision", 0) == edit.expected
            for r in plan.get("refs", [])
        ) and valid(p, plan):
            jobs.append((x["id"], x["status"]))
    signature = sha(
        json.dumps(
            [
                base,
                actor,
                key,
                edit.expected,
                edit.action,
                text,
                expires,
                affected,
                jobs,
            ],
            sort_keys=True,
        )
    )
    if apply:
        if signature != edit.confirmation:
            raise HTTPException(409, "影响范围已变化，请重新预览")
        db.execute(
            "INSERT INTO knowledge VALUES(?,?,?,?,?,?,?,?,?,?)",
            (
                base,
                key,
                edit.expected + 1,
                edit.action,
                text,
                sha(text),
                expires,
                actor,
                time.time(),
                json.dumps(jobs),
            ),
        )
    return dict(
        confirmation=signature,
        templates=[t["title"] for t in affected],
        count=len(jobs),
        statuses=dict(Counter(status for _, status in jobs)),
        tasks=[k for k, _ in jobs[:20]],
    )
