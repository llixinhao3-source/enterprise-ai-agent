"""Workspace-scoped business forms. Only approved runtime tools are selectable."""

import json
import os
import re
import time
import uuid
from datetime import date
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

import connector_gateway
import governance
import model_gateway
import runtime
import service
import strategy
import studio_search
import studio_trace
import tool_gateway
import workflows

SCHEMA = """
CREATE TABLE IF NOT EXISTS studio_versions(
 name TEXT, rev INTEGER, spec TEXT NOT NULL, source INTEGER,
 PRIMARY KEY(name,rev));
"""


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)


class Column(Strict):
    name: str = Field(min_length=1, max_length=24, pattern=r"^[^\r\n：:]+$")
    kind: Literal["text", "integer", "date"]
    example: str = Field(min_length=1, max_length=100)


Word = Annotated[str, Field(min_length=2, max_length=24)]
Phrase = Annotated[str, Field(min_length=2, max_length=60)]


class Spec(Strict):
    connector: str = Field(default="", max_length=24)
    exclusions: list[Word] = Field(default_factory=list, max_length=5)
    aliases: list[Word] = Field(default_factory=list, max_length=5)
    terms: list[Word] = Field(default_factory=list, max_length=5)
    phrases: list[Phrase] = Field(default_factory=list, max_length=3)
    key: str = Field(pattern=r"^[a-z][a-z0-9_]{1,31}$")
    title: str = Field(min_length=1, max_length=48)
    fields: list[Column] = Field(min_length=1, max_length=6)
    policy: str = Field(min_length=1, max_length=800)
    risk: Literal["normal", "high"]
    approvals: int = Field(ge=1, le=2)
    submitter: str = Field(max_length=80)
    model: str = Field(max_length=80)
    tool: Literal["ticket", "note"]


class Draft(Strict):
    spec: Spec
    revision: int = Field(ge=0)


class Version(Strict):
    key: str
    revision: int = Field(gt=0)


class Restore(Version):
    source: int = Field(gt=0)


class Request(Version):
    values: dict[str, str]


class Vote(Strict):
    job: int = Field(gt=0)
    approved: bool


def read(db, key, rev=None):
    row = db.execute(
        "SELECT rev,spec FROM studio_versions WHERE name=? AND (? IS NULL OR rev=?) ORDER BY rev DESC LIMIT 1",
        (key, rev, rev),
    ).fetchone()
    if not row:
        raise ValueError("未找到业务版本")
    return row[0], Spec.model_validate_json(row[1])


def render(spec, values):
    if len(values) != len(spec.fields) or set(values) != {f.name for f in spec.fields}:
        raise ValueError("请按当前版本填写所有字段，字段名不可重复")
    lines = [spec.title]
    for f in spec.fields:
        val = values[f.name].strip()
        if not val or len(val) > 100 or not val.isprintable():
            raise ValueError(f"{f.name} 需填写 1 到 100 个可打印字符")
        if f.kind == "integer" and not re.fullmatch("[1-9][0-9]{0,8}", val):
            raise ValueError(f"{f.name} 需填写最多九位的正整数")
        if f.kind == "date":
            try:
                if date.fromisoformat(val).isoformat() != val:
                    raise ValueError()
            except ValueError:
                raise ValueError(f"{f.name} 需填写有效日期 YYYY-MM-DD") from None
        lines.append(f"{f.name}：{val}")
    return "\n".join(lines)


def access(db, spec):
    people = tool_gateway.roster()
    control = tool_gateway.controls(db, spec.tool)
    for role, names in people.items():
        allowed = control[role + "s"]
        people[role] = set(
            names if allowed is None else set(names).intersection(allowed)
        )
    if spec.submitter:
        people["submitter"] &= {spec.submitter}
    return people


def required(spec, text):
    return max(
        spec.approvals,
        governance.POLICY["default"],
        strategy.RULES["min_reviews"] if strategy.risk(text) else 1,
    )


def check(db, spec):
    tests = []

    def test(name, ok):
        tests.append({"name": name, "ok": bool(ok)})

    sample = {f.name: f.example for f in spec.fields}
    text = ""
    try:
        text = render(spec, sample)
        test("示例申请通过", True)
    except ValueError as e:
        test(str(e), False)
    for f in spec.fields:
        for label, invalid in [
            ("缺失", {k: v for k, v in sample.items() if k != f.name}),
            ("错误", {**sample, f.name: " " if f.kind == "text" else "-1"}),
        ]:
            try:
                render(spec, invalid)
            except ValueError:
                blocked = True
            else:
                blocked = False
            test(f"拒绝{label}的{f.name}", blocked)
    test("高风险须双人审批", spec.risk != "high" or spec.approvals == 2)
    people = access(db, spec)
    test(
        "有可提交成员且独立审批人数充足",
        people["submitter"]
        and all(
            len(people["reviewer"] - {s}) >= required(spec, text)
            for s in people["submitter"]
        ),
    )
    rule = tool_gateway.policy(db, spec.tool)
    test(
        "工具启用、业务获准且有剩余额度",
        spec.tool not in workflows.disabled(db)
        and (rule["allowed"] is None or "custom_" + spec.key in rule["allowed"])
        and (rule["daily_limit"] is None or rule["used"] < rule["daily_limit"]),
    )
    test(
        "规则模式或已配置模型路由",
        not spec.model or spec.model in model_gateway.routes(),
    )
    if spec.connector:
        test(
            "连接器已注册且字段匹配",
            connector_gateway.available(db, spec.connector, sample),
        )
    return {"tests": tests, "passed": all(t["ok"] for t in tests), "preview": text}


def validate(db, spec):
    report = check(db, spec)
    if not report["passed"]:
        raise ValueError(
            "预检失败，" + "、".join(t["name"] for t in report["tests"] if not t["ok"])
        )
    return report


def publish(db, body):
    with db:
        db.execute("BEGIN IMMEDIATE")
        source = None
        if isinstance(body, Restore):
            if body.source >= body.revision:
                raise ValueError("请选择更早版本")
            source, spec = read(db, body.key, body.source)
        else:
            spec = body.spec
        rev = db.execute(
            "SELECT COALESCE(MAX(rev),0) FROM studio_versions WHERE name=?", (spec.key,)
        ).fetchone()[0]
        if rev != body.revision:
            raise ValueError("版本已变化，请刷新后重试")
        result = validate(db, spec)
        db.execute(
            "INSERT INTO studio_versions VALUES(?,?,?,?)",
            (spec.key, rev + 1, spec.model_dump_json(), source),
        )
        governance.log(
            db,
            "studio_restore" if source else "studio_publish",
            scenario="custom_" + spec.key,
            revision=rev + 1,
            source=source,
        )
        return dict(**result, revision=rev + 1)


def prepare(db, body):
    rev, spec = read(db, body.key)
    if rev != body.revision:
        raise ValueError("版本已变化，请刷新后重试")
    people = access(db, spec)
    member = governance.owner()
    if member not in people["submitter"]:
        raise ValueError("无此业务提交权限")
    text = render(spec, body.values)
    if spec.connector == "calendar" and set(
        connector_gateway.CATALOG["calendar"]["fields"]
    ) <= set(body.values):
        connector_gateway.slot(body.values)
    if len(people["reviewer"] - {member}) < required(spec, text):
        raise ValueError("独立审批人数不足")
    validate(db, spec)
    return spec, text


class Bundle(Strict):
    items: list[Request] = Field(min_length=2, max_length=2)


def submit(db, body):
    return {"job": submit_many(db, [body])[0]}


def preflight(db, body):
    spec, text = prepare(db, body)
    observation = {"id": uuid.uuid4().hex, "calls": [], "ms": None}
    result = {"usage": []}
    if spec.model:
        start = time.perf_counter()
        result = service.metered(
            "selector",
            {"model": spec.model, "studio_review": {"制度": spec.policy, "申请": text}},
            calls=observation["calls"],
        )
        observation["ms"] = round((time.perf_counter() - start) * 1000, 3)
        if result["choice"] != "符合":
            raise ValueError("模型预审未通过，请核对申请和制度")
    return result["usage"], observation


def submit_many(db, items):
    if len({item.key for item in items}) != len(items):
        raise ValueError("请分别选择不同业务")
    for item in items:
        prepare(db, item)
    usage = [preflight(db, item) for item in items]
    jobs = []
    with db:
        db.execute("BEGIN IMMEDIATE")
        for body, (calls, observation) in zip(items, usage, strict=True):
            spec, text = prepare(db, body)
            scene = "custom_" + spec.key
            context = {
                "citation": f"{scene}@{body.revision}",
                "studio": dict(**spec.model_dump(), revision=body.revision),
                "usage": calls,
                "observation": observation,
            }
            if spec.connector:
                context["connector_values"] = body.values
            job = runtime.record_locked(
                db,
                text,
                spec.tool,
                "pass",
                (scene, workflows.prepare(scene, spec.tool, [])),
                context,
            )
            jobs.append(job)
        if len(jobs) > 1:
            for job in jobs:
                governance.log(db, "studio_bundle", job, items=jobs)
    return jobs


class Utterance(Strict):
    text: str = Field(min_length=1, max_length=300)


def router_alias():
    alias = os.getenv("STUDIO_ROUTER", "")
    return alias if alias and alias in model_gateway.routes() else ""


def suggest(db, body):
    alias = router_alias()
    if not alias:
        raise ValueError("未启用语义推荐")
    available = versions_for(db, "submitter")
    if not 1 <= len(available) <= 12:
        raise ValueError("请手动选择业务，语义推荐支持 1 至 12 个可办业务")
    available = [
        v for v in available if not studio_search.excluded(body.text, v["spec"])
    ]
    if not available:
        return {"candidate": None}
    vector = bool(os.getenv("STUDIO_BGE_DIR"))
    if vector:
        ranked, _ = studio_search.rank(body.text, [v["spec"] for v in available])
        indices = studio_search.shortlist(ranked)
        if not indices:
            return {"candidate": None}
        available = [available[i] for i in indices]
    request = studio_search.prompt(body.text, [v["spec"] for v in available], alias)
    choice = service.metered("selector", request)["choice"]
    if choice not in request["studio_route"] or (vector and choice != "1"):
        return {"candidate": None}
    picked = available[int(choice) - 1]
    key = picked["spec"].key
    rev = picked["revision"]
    current, spec = read(db, key)
    if current != rev or governance.owner() not in access(db, spec)["submitter"]:
        raise ValueError("业务已变化，请刷新后再试")
    return {"candidate": {"key": key, "revision": rev}}


def versions_for(db, actor):
    versions = []
    seen = set()
    for key, rev, data, source in db.execute(
        "SELECT name,rev,spec,source FROM studio_versions ORDER BY name,rev DESC"
    ):
        spec = Spec.model_validate_json(data)
        if actor != "admin" and (
            key in seen
            or actor != "submitter"
            or governance.owner() not in access(db, spec)["submitter"]
        ):
            seen.add(key)
            continue
        seen.add(key)
        versions.append({"revision": rev, "spec": spec, "source": source})
    return versions


def state(db, actor):
    versions = versions_for(db, actor)
    admin = actor == "admin"
    scheduler = connector_gateway.scheduler.snapshot(db) if admin else None
    diagnostics = []
    jobs = []
    for job, text, status, payload in db.execute(
        """SELECT j.id,j.body,j.status,c.payload FROM jobs j JOIN context c ON j.id=c.job JOIN custody u ON u.job=j.id
    WHERE json_extract(c.payload,'$.studio') IS NOT NULL AND (?='' OR u.owner=?) ORDER BY j.status='pending' DESC,j.id DESC LIMIT 100""",
        (governance.private(), governance.private()),
    ):
        context = json.loads(payload)
        jobs.append(
            {
                "job": job,
                "text": text,
                "status": status,
                "spec": context["studio"],
                "approval": governance.snapshot(db, job),
                "transfer": connector_gateway.history(db, job),
            }
        )
        if admin:
            diagnostics.append(studio_trace.project(
                db, job, status, context, jobs[-1]["transfer"], scheduler["online"]
            ))
    return {
        "diagnostics": diagnostics,
        "versions": versions,
        "registry": connector_gateway.registry(db) if admin else {},
        "scheduler": scheduler,
        "transfers": connector_gateway.queue(db) if admin else [],
        "suggest": actor == "submitter"
        and bool(router_alias())
        and 0 < len(versions) <= 12,
        "jobs": jobs,
        "models": sorted(model_gateway.routes()) if admin else [],
        "members": tool_gateway.roster()["submitter"] if admin else [],
    }
