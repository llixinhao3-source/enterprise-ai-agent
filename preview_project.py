"""Opt-in, named-member project endpoints. Workers use trusted local configuration."""

import project_review
import project_corrections
import project_alerts
import project_acceptance, project_trial
import project_trace, project_knowledge, project_followup
import project_media, project_controls
from typing import Literal
import project_health, project_versions
import project_plugins
import project_pipeline
import asyncio, threading, logging
import preview_tools, preview_planner, project_catalog, project_store, model_gateway
import hashlib, json, os, sqlite3, tempfile, time, uuid
from contextlib import contextmanager
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from access import role
import governance, workspace

ROOT = Path(__file__).resolve().parent
router = APIRouter(
    prefix="/projects", dependencies=[Depends(role), Depends(project_catalog.choose)]
)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def encode(data):
    return json.dumps(data, ensure_ascii=False, sort_keys=True)


def settings():
    return project_catalog.current()


def configured(db):
    base = settings()
    row = db.execute(
        "SELECT revision,body FROM editions WHERE project=? AND base=? ORDER BY revision DESC LIMIT 1",
        (base["project"], digest(encode(base).encode())),
    ).fetchone()
    if row:
        base = dict(base, templates=json.loads(row["body"]), edition=row["revision"])
    agents = {
        r["name"]: json.loads(r["config"])
        for r in db.execute("SELECT name,config FROM assistants")
    }
    if agents:
        base = dict(base, assistants=agents)
    if seq := project_versions.revision(db):
        base = dict(base, workflow_revision=seq)
    if docs := project_knowledge.load(db, digest(encode(settings()).encode())):
        base = dict(base, knowledge=docs)
    return base


class Template(BaseModel, extra="forbid"):
    title: str = Field(min_length=1, max_length=32)
    terms: list[str] = Field(min_length=1, max_length=16)
    query: str = Field(min_length=1, max_length=100)
    sources: list[str] = Field(min_length=1, max_length=5)
    script: list[tuple[str, int]] = Field(min_length=3, max_length=3)
    points: int = Field(ge=0, le=1000)


class Edition(BaseModel, extra="forbid"):
    expected: str
    templates: dict[str, Template] = Field(min_length=1, max_length=12)


def admin(db):
    p = configured(db)
    who, position = governance.identity.get()
    if not who or position != "admin" or workspace.scope.get() != p["space"]:
        raise HTTPException(403, "仅限本部门管理员")
    return p


def catalog(p):
    return dict(
        expected=digest(encode(p).encode()),
        revision=p.get("edition", 0),
        templates=p["templates"],
    )


@router.get("/config/current")
def config():
    with store() as db:
        return catalog(admin(db))


def source_version():
    return digest(encode(settings()).encode())


def validate_edition(db, p, body):
    if not p["active"] or blocked(db, p):
        raise HTTPException(403, "授权已撤回")
    import re

    if catalog(p)["expected"] != body.expected:
        raise HTTPException(409, "配置已更新，请重新读取")
    refs = [dict(id=d["id"], quote=d["text"]) for d in authorized_docs(p)]
    terms = set()
    templates = body.model_dump()["templates"]
    results = []
    for key, t in templates.items():
        if key == "clarify" or not re.fullmatch("[a-z][a-z0-9_]{0,30}", key):
            raise HTTPException(422, "模板标识无效")
        for word in t["terms"]:
            if not word.strip() or len(word) > 24 or word in terms:
                raise HTTPException(422, "识别词为空或重复")
            terms.add(word)
        if any(k not in t["sources"] or i < 0 for k, i in t["script"]):
            raise HTTPException(422, "分镜必须引用已选来源")
        lines, bound = preview_planner.compose(t, refs)
        project_plugins.run(p, "proposal", t["title"], bound)
        results.append(
            dict(
                title=t["title"], lines=lines, points=t["points"], sources=t["sources"]
            )
        )
    for agent in p.get("assistants", {}).values():
        for key in agent["profiles"]:
            if key not in templates or not set(templates[key]["sources"]) <= set(
                agent["sources"]
            ):
                raise HTTPException(409, "请先调整助手的用途与资料范围")
    return templates, results


def apply_edition(db, p, body):
    templates, _ = validate_edition(db, p, body)
    base = source_version()
    rev = p.get("edition", 0) + 1
    # Also keep previously published assistant revisions for this template.
    db.execute(
        "INSERT INTO template_pins VALUES(?,?) ON CONFLICT DO NOTHING",
        (version(p), base),
    )
    db.execute(
        "INSERT INTO template_pins SELECT previous,? FROM releases WHERE policy=? ON CONFLICT DO NOTHING",
        (base, project_versions.base(p)),
    )
    db.execute(
        "INSERT INTO editions VALUES(?,?,?,?)",
        (p["project"], base, rev, encode(templates)),
    )
    db.execute("DELETE FROM template_drafts")
    db.execute("DELETE FROM flow_drafts")
    audit(db, p["project"], "publish:" + str(rev))
    return catalog(configured(db))


@router.put("/config/current")
def publish(body: Edition):
    with store() as db:
        return apply_edition(db, admin(db), body)


@router.get("/config/history")
def template_history():
    with store() as db:
        p = admin(db)
        if blocked(db, p) or not p["active"]:
            raise HTTPException(403, "授权已撤回")
        rows = db.execute(
            "SELECT revision,body FROM editions WHERE project=? AND base=? ORDER BY revision DESC LIMIT 30",
            (p["project"], source_version()),
        )
        items = [
            dict(revision=r["revision"], templates=json.loads(r["body"])) for r in rows
        ]
        items.append(dict(revision=0, templates=settings()["templates"]))
        draft = db.execute(
            "SELECT body FROM template_drafts WHERE actor=?",
            (governance.identity.get()[0],),
        ).fetchone()
        return dict(
            current=catalog(p),
            items=items,
            draft=json.loads(draft["body"]) if draft else None,
            docs=[
                dict(
                    id=d["id"],
                    source=d["source"],
                    digest=digest(d["text"].encode()),
                    lines=d["text"].split("｜"),
                )
                for d in authorized_docs(p)
            ],
        )


@router.post("/config/test")
def test_edition(body: Edition):
    with store() as db:
        p = admin(db)
        _, results = validate_edition(db, p, body)
        key = uuid.uuid4().hex
        db.execute(
            "INSERT INTO template_drafts VALUES(?,?,?) ON CONFLICT(actor) DO UPDATE SET id=excluded.id,body=excluded.body",
            (governance.identity.get()[0], key, encode(body.model_dump())),
        )
        return dict(id=key, results=results)


@router.post("/config/publish/{key}")
def publish_edition(key: str):
    with store() as db:
        p = admin(db)
        row = db.execute(
            "SELECT body FROM template_drafts WHERE id=? AND actor=?",
            (key, governance.identity.get()[0]),
        ).fetchone()
        if not row:
            raise HTTPException(409, "请重新试跑模板")
        return apply_edition(db, p, Edition(**json.loads(row["body"])))


def transport():
    return os.getenv("PREVIEW_TRANSPORT", "local")


def invoke(tool, **payload):
    try:
        if transport() == "mcp":
            return asyncio.run(preview_tools.call(tool, payload))
        if transport() == "local":
            return preview_tools.local(tool, payload)
        raise ValueError("unknown transport")
    except Exception as exc:
        raise HTTPException(503, "专项服务暂不可用，请检查本地环境后重试") from exc


def dispatch(key, tool, **payload):
    with store() as db:
        p = settings()
        authorize(db, p)
        allowed = (
            tool in p.get("tools", preview_tools.TOOLS) and tool in preview_tools.TOOLS
        )
        audit(db, key, tool + (":start" if allowed else ":denied"))
    if not allowed:
        raise HTTPException(403, "该工具未获项目授权")
    try:
        result = invoke(tool, **payload)
    except Exception:
        with store() as db:
            audit(db, key, tool + ":failed")
        raise
    with store() as db:
        audit(db, key, tool + ":ok")
    return result


def store():
    return project_store.transaction(settings()["project"])


def audit(db, key, event):
    db.execute(
        "INSERT INTO events(job,actor,event,at) VALUES(?,?,?,?)",
        (key, governance.identity.get()[0], event, time.time()),
    )


def authorized_docs(p):
    return list(project_knowledge.active(p))


def blocked(db, p):
    return (
        db.execute(
            "SELECT 1 FROM blocked_assets WHERE digest=?", (p["asset"],)
        ).fetchone()
        or db.execute(
            "SELECT 1 FROM revoked WHERE project=?", (p["project"],)
        ).fetchone()
    )


def authorize(db, p):
    who, position = governance.identity.get()
    if (
        not who
        or position != "submitter"
        or blocked(db, p)
        or not p["active"]
        or who not in p["members"]
        or workspace.scope.get() != p["space"]
        or db.execute(
            "SELECT 1 FROM revoked WHERE project=?", (p["project"],)
        ).fetchone()
    ):
        raise HTTPException(403, "该项目未授权或已撤回")
    return who


def paths():
    return project_catalog.files()


def version(p):
    image, ref = paths()
    if (
        digest(image.read_bytes()) != p["asset"]
        or digest(ref.read_bytes()) != p["reference"]
    ):
        raise HTTPException(409, "图片与授权版本不符，请重新核对")
    return digest(encode({k: v for k, v in p.items() if k != "knowledge"}).encode())


def get(db, key):
    p = configured(db)
    owner = authorize(db, p)
    row = db.execute(
        "SELECT * FROM previews WHERE id=? AND owner=?", (key, owner)
    ).fetchone()
    if not row:
        raise HTTPException(404, "未找到本人的任务")
    if row["rev"] != version(p) and (
        row["status"] in ("pending", "rework")
        or not (
            project_versions.compatible(db, p, row["rev"])
            or db.execute(
                "SELECT 1 FROM template_pins WHERE previous=? AND source=?",
                (row["rev"], source_version()),
            ).fetchone()
        )
    ):
        raise HTTPException(409, "资料或授权已变化，请重新提交")
    project_knowledge.require(p, json.loads(row["plan"]))
    return row


def view(db, row):
    history = [
        dict(x)
        for x in db.execute(
            "SELECT actor,event,at FROM events WHERE job=? ORDER BY rowid", (row["id"],)
        )
    ]
    return dict(
        id=row["id"],
        status=row["status"],
        plan=json.loads(row["plan"]),
        receipt=json.loads(row["receipt"] or "null"),
        history=history,
        feedback=dict(f)
        if (
            f := db.execute(
                "SELECT category,note,resolution FROM feedback WHERE job=?",
                (row["id"],),
            ).fetchone()
        )
        else None,
        media=media_options(settings()) if row["status"] == "done" else [],
        drafts=[
            d["kind"]
            for d in db.execute(
                "SELECT kind FROM drafts WHERE job=? AND data IS NOT NULL", (row["id"],)
            )
        ],
        decision=dict(vote)
        if (
            vote := db.execute(
                "SELECT reviewer,approved,note FROM decisions WHERE job=?", (row["id"],)
            ).fetchone()
        )
        else None,
        background=os.getenv("PREVIEW_ASYNC") == "1",
        scheduled=bool(
            db.execute("SELECT 1 FROM queue WHERE id=?", (row["id"],)).fetchone()
        ),
    )


class Brief(BaseModel, extra="forbid"):
    text: str = Field(min_length=1, max_length=240)
    assistant: str = Field(default="", max_length=48)
    retry_of: str = Field(default="", max_length=32)
    token: str = Field(min_length=8, max_length=100)


@router.post("/plan")
def plan(body: Brief):
    with store() as db:
        p = configured(db)
        owner = authorize(db, p)
        rev = version(p)
        existing = db.execute(
            "SELECT id FROM previews WHERE owner=? AND token=?", (owner, body.token)
        ).fetchone()
        if existing:
            data = view(db, get(db, existing["id"]))
            if (
                data["plan"]["text"] != body.text
                or data["plan"].get("assistant", "") != body.assistant
            ):
                raise HTTPException(409, "请求号已使用")
            return data
        key = uuid.uuid4().hex
        if (
            body.retry_of
            and not db.execute(
                "SELECT 1 FROM requests WHERE id=? AND owner=? AND source=? AND result='uncertain'",
                (body.retry_of, owner, source_version()),
            ).fetchone()
        ):
            raise HTTPException(409, "请重新核对需求")
        if body.retry_of:
            project_followup.guard(db, body.retry_of, body)
        db.execute(
            "INSERT INTO requests VALUES(?,?,?,?,?,?,?,?)",
            (
                key,
                time.time(),
                owner,
                p.get("workflow_revision", 0),
                p.get("edition", 0),
                "planning",
                source_version(),
                body.retry_of,
            ),
        )
        audit(db, key, "received")
    try:
        return build_plan(body, p, owner, rev, key)
    except Exception as err:
        code = getattr(err, "status_code", 500)
        if isinstance(err, preview_planner.Uncertain):
            err.detail["request_id"] = key
        reason = (
            "uncertain"
            if isinstance(err, preview_planner.Uncertain)
            else "clarify"
            if code == 422
            else "error:" + str(code)
        )
        with store() as db:
            db.execute("UPDATE requests SET result=? WHERE id=?", (reason, key))
            if isinstance(err, preview_planner.Uncertain):
                project_followup.record(db, key, body, err.detail["choices"])
            audit(db, key, reason)
        raise


def build_plan(body, p, owner, rev, key):
    def meter(rows, estimate):
        with store() as db:
            db.execute(
                "INSERT INTO inference VALUES(?,?,?,?,?)",
                (p["project"], owner, key, encode(rows), estimate),
            )
            audit(db, key, "inference")

    agent = p.get("assistants", {}).get(body.assistant)
    if body.assistant and not agent:
        raise HTTPException(404, "助手已移除")
    if agent:
        with store() as db:
            if agent["model"] and agent["model"] not in enabled_models(db):
                raise HTTPException(409, "请重新核对模型路由")
        if not set(agent["tools"]) <= set(p["tools"]) or not {
            "search",
            "inspect",
        } <= set(agent["tools"]):
            raise HTTPException(403, "助手工具未授权")
        profiles = {
            k: t
            for k, t in p["templates"].items()
            if k in agent["profiles"] and set(t["sources"]) <= set(agent["sources"])
        }
        if not profiles:
            raise HTTPException(409, "助手与资料授权不匹配")
        p = dict(
            p,
            templates=profiles,
            model=agent["model"],
            documents=[d for d in p["documents"] if d["id"] in agent["sources"]],
        )

    decision = {}

    def reserve():
        with store() as db:
            current = configured(db)
            authorize(db, current)
            if version(current) != rev:
                raise HTTPException(409, "配置已变化")
            # Restoring the evaluated template set keeps a new audit revision.
            routing_policy = current
            if (
                current.get("edition")
                and p["templates"] == current["templates"] == settings()["templates"]
            ):
                routing_policy = dict(current, edition=0)
            alias = project_controls.choose(
                db, routing_policy, body.text, enabled_models(db), key, decision
            )
            audit(db, key, "reserve:" + alias)
            return alias

    checks = project_plugins.run(p, "input", body.text)
    with store() as db:
        audit(db, key, "routing")
        if trial_enabled(p) and not body.retry_of:
            p = dict(p, _trial=project_trial.allocation(db, source_version(), key))
    t, routing = preview_planner.select(p, body.text, meter, reserve)
    if decision:
        routing["selection"] = decision
    branch = (agent or {}).get("branches", {}).get(routing.get("template"), "inherit")
    tools = list((agent or p).get("tools", preview_tools.TOOLS))
    if branch == "draft":
        tools = [k for k in tools if k != "render"]
    with store() as db:
        audit(db, key, "plan:" + routing["via"])
    image, ref = paths()
    stages = (agent or {}).get("stages", ["focus", "search", "inspect"])
    lines, refs, report = [], [], {}
    visited = []
    for stage in stages:
        visited.append(stage)
        if stage == "search":
            refs = dispatch(
                key,
                "search",
                space=p["space"],
                project=p["project"],
                query=t.get("query", body.text),
                documents=authorized_docs(p),
            )
            lines, refs = preview_planner.compose(t, refs)
        elif stage == "inspect":
            report.update(
                dispatch(key, "inspect", reference=str(ref), candidate=str(image))
            )
            if report["asset"] != p["asset"] or report["reference"] != p["reference"]:
                raise HTTPException(409, "素材发生变化")
        elif stage == "focus":
            try:
                score = project_pipeline.sharpness(image, p["asset"])
            except (OSError, ValueError):
                raise HTTPException(409, "原图无法核验，请更换素材") from None
            report.update(focus=score, minimum=p.get("min_focus", 0))
            if score < report["minimum"]:
                report.update(state="blur", asset=p["asset"], reference=p["reference"])
                break
    if any(
        digest(r["quote"].encode()) != r["digest"]
        or not any(
            (r["id"], r["source"], r["quote"]) == (d["id"], d["source"], d["text"])
            for d in authorized_docs(p)
        )
        for r in refs
    ):
        raise HTTPException(409, "引用与授权原文不符")
    for r in refs:
        r["revision"] = p.get("knowledge", {}).get(r["id"], {}).get("rev", 0)
    status = "pending" if report["state"] == "no_alert" else "rework"
    if status == "pending":
        checks.extend(project_plugins.run(p, "proposal", body.text, refs))
    evidence = (
        project_acceptance.evidence(p, authorized_docs(p), refs, t["script"], lines)
        if lines
        else None
    )
    if status == "pending" and (not evidence or "structure" not in report):
        raise HTTPException(409, "缺少引用或结构检查，请核对项目适配器")
    data = dict(
        evidence=evidence,
        checks=checks,
        project=p["project"],
        assistant=body.assistant,
        stages=visited,
        transitions=(agent or {}).get("transitions", False),
        branch=branch,
        workflow_revision=p.get("workflow_revision", 0),
        template_revision=p.get("edition", 0),
        review=project_versions.review(
            p, agent, routing.get("template"), t, checks, routing["via"]
        ),
        tools=tools,
        version=p["version"],
        text=body.text,
        lines=lines,
        refs=refs,
        routing=routing,
        title=t["title"],
        transport=transport(),
        check=report,
        license=p["license"],
        points=t["points"],
    )
    with store() as db:
        current = configured(db)
        authorize(db, current)
        if version(current) != rev:
            raise HTTPException(409, "配置已变化，请重新核对")
        for entry in routing.get("usage", []):
            project_trial.verify(db, source_version(), entry.get("gate", {}))
        project_knowledge.require(current, data)
        if body.retry_of and (routing["via"] != "rules" or status != "pending"):
            raise HTTPException(409, "请核对用途和资料")
        inserted = db.execute(
            "INSERT INTO previews(id,owner,token,plan,rev,status) VALUES(?,?,?,?,?,?) ON CONFLICT DO NOTHING",
            (key, owner, body.token, encode(data), rev, status),
        ).rowcount
        db.execute(
            "UPDATE requests SET result=? WHERE id=?",
            ("saved" if inserted else "duplicate", key),
        )
        if inserted:
            if body.retry_of:
                project_followup.close(db, body.retry_of, key)
                audit(db, body.retry_of, "answered")
            audit(db, key, status)
        else:
            key = db.execute(
                "SELECT id FROM previews WHERE owner=? AND token=?", (owner, body.token)
            ).fetchone()["id"]
        row = get(db, key)
        if (
            json.loads(row["plan"])["text"] != body.text
            or json.loads(row["plan"]).get("assistant", "") != body.assistant
        ):
            raise HTTPException(409, "请求号已使用")
        return view(db, row)


@router.get("/{key}")
def read(key: str):
    with store() as db:
        return view(db, get(db, key))


def advance(db, row, queue):
    draft = json.loads(row["plan"])
    if "render" not in draft.get("tools", preview_tools.TOOLS):
        raise HTTPException(403, "该助手仅允许生成方案")
    key = row["id"]
    if row["status"] in ("rework", "rejected"):
        raise HTTPException(409, "请返工并重新提交")
    if row["status"] == "pending":
        state = "review" if draft.get("review") else "queued"
        db.execute("UPDATE previews SET status=? WHERE id=?", (state, key))
        audit(db, key, "submitted" if state == "review" else "confirmed")
    row = get(db, key)
    if queue and row["status"] in ("queued", "failed", "running"):
        schedule(db, key)
    return view(db, row)


def schedule(db, key):
    if db.execute(
        "INSERT INTO queue(id,queued) VALUES(?,?) ON CONFLICT DO NOTHING",
        (key, time.time()),
    ).rowcount:
        audit(db, key, "scheduled")


@router.post("/{key}/confirm")
def confirm(key: str):
    with store() as db:
        return advance(db, get(db, key), False)


@router.post("/{key}/execute")
def execute(key: str):
    with store() as db:
        row = get(db, key)
        if row["status"] == "done":
            return view(db, row)
        if row["status"] not in ("queued", "failed") and not (
            row["status"] == "running"
            and time.time() - row["started"] > project_health.LEASE_SECONDS
        ):
            raise HTTPException(409, "任务未确认或正在执行")
        draft = json.loads(row["plan"])
        if (
            draft.get("review")
            and not db.execute(
                "SELECT 1 FROM decisions WHERE job=? AND approved=1", (key,)
            ).fetchone()
        ):
            raise HTTPException(409, "尚未签批")
        attempt = row["attempt"] + 1
        db.execute(
            "UPDATE previews SET status='running',attempt=?,started=? WHERE id=?",
            (attempt, time.time(), key),
        )
        db.execute("UPDATE queue SET tries=tries+1 WHERE id=?", (key,))
        audit(db, key, "running")
        draft = json.loads(row["plan"])
    start = time.monotonic()
    try:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "preview.mp4"
            receipt = dispatch(
                key,
                "render",
                candidate=str(paths()[0]),
                asset=draft["check"]["asset"],
                lines=draft["lines"],
                output=str(out),
            )
            if draft.get("transitions"):
                project_pipeline.finish(out, receipt)
            project_acceptance.video(out, receipt)
            raw = out.read_bytes()
            if (
                receipt["sha256"] != digest(raw)
                or receipt["asset"] != draft["check"]["asset"]
            ):
                raise HTTPException(409, "成片校验失败")
        with store() as db:
            current = get(db, key)
            if current["attempt"] != attempt or current["status"] != "running":
                raise HTTPException(409, "本次执行已失效")
            receipt.update(
                points=draft["points"],
                render_ms=round((time.monotonic() - start) * 1000),
                attempt=attempt,
            )
            db.execute(
                "UPDATE previews SET status='done',video=?,receipt=? WHERE id=?",
                (raw, encode(receipt), key),
            )
            db.execute("DELETE FROM queue WHERE id=?", (key,))
            audit(db, key, "delivered")
            return view(db, get(db, key))
    except Exception:
        with store() as db:
            if db.execute(
                "UPDATE previews SET status='failed' WHERE id=? AND attempt=? AND status='running'",
                (key, attempt),
            ).rowcount:
                audit(db, key, "stopped")
                db.execute(
                    "UPDATE queue SET after=? WHERE id=?", (time.time() + 3, key)
                )
                db.execute("DELETE FROM queue WHERE id=? AND tries>=2", (key,))
        raise


@router.post("/access/revoke/project")
def revoke():
    p = settings()
    user, position = governance.identity.get()
    if not user or position != "admin" or workspace.scope.get() != p["space"]:
        raise HTTPException(403, "仅限项目管理员")
    with store() as db:
        db.execute(
            "INSERT INTO revoked VALUES(?) ON CONFLICT DO NOTHING", (p["project"],)
        )
        audit(db, p["project"], "revoked")
    return {"revoked": True}


@router.get("/{key}/file/{kind}")
def file(key: str, kind: str):
    with store() as db:
        if governance.identity.get()[1] == "reviewer" and kind == "image":
            p, name = reviewer(db)
            row = db.execute(
                "SELECT plan FROM previews WHERE id=? AND (rev=? OR rev IN (SELECT previous FROM releases WHERE policy=? UNION SELECT previous FROM template_pins WHERE source=?)) AND status='review' AND owner<>?",
                (key, version(p), project_versions.base(p), source_version(), name),
            ).fetchone()
            if not row:
                raise HTTPException(404, "待审批任务不存在")
            project_knowledge.require(p, json.loads(row["plan"]))
        else:
            row = get(db, key)
        if kind == "image":
            raw = paths()[0].read_bytes()
            if digest(raw) != json.loads(row["plan"])["check"]["asset"]:
                raise HTTPException(409, "图片已变化")
            mime = "image/png" if raw.startswith(b"\x89PNG") else "image/jpeg"
        elif kind == "video" and row["status"] == "done":
            raw = row["video"]
            if digest(raw) != json.loads(row["receipt"])["sha256"]:
                raise HTTPException(409, "成片已变化")
            mime = "video/mp4"
        else:
            raise HTTPException(404, "暂无文件")
        return Response(
            content=raw, media_type=mime, headers={"Cache-Control": "no-store"}
        )


@router.get("/options/current/brief")
def options():
    p = settings()
    with store() as db:
        authorize(db, p)
    return {"brief": p["brief"]}


@router.get("/tasks/usage")
def usage():
    from decimal import Decimal

    with store() as db:
        p = configured(db)
        owner = authorize(db, p)
        data = db.execute(
            "SELECT usage,estimate FROM inference WHERE project=? AND owner=?",
            (p["project"], owner),
        ).fetchall()
        calls = [entry for row in data for entry in json.loads(row["usage"])]
        return dict(
            calls=len(calls),
            input=sum(e["input"] or 0 for e in calls),
            output=sum(e["output"] or 0 for e in calls),
            unpriced=sum(r["estimate"] is None for r in data),
            priced_cny=str(
                sum(Decimal(r["estimate"]) for r in data if r["estimate"] is not None)
            ),
        )


@router.get("/tasks/recent")
def recent():
    with store() as db:
        p = configured(db)
        owner = authorize(db, p)
        rows = db.execute(
            "SELECT id,status,plan,attempt,receipt FROM previews WHERE owner=? AND (rev=? OR (status NOT IN ('pending','rework') AND rev IN (SELECT previous FROM releases WHERE policy=? UNION SELECT previous FROM template_pins WHERE source=?))) ORDER BY rowid DESC LIMIT 20",
            (owner, version(p), project_versions.base(p), source_version()),
        ).fetchall()
        return [
            dict(
                id=r["id"],
                status=r["status"]
                if project_knowledge.valid(p, json.loads(r["plan"]))
                else "outdated",
                title=json.loads(r["plan"]).get("title", "短片"),
                attempt=r["attempt"],
                points=json.loads(r["receipt"])["points"] if r["receipt"] else 0,
            )
            for r in rows
        ]


@router.post("/{key}/queue")
def enqueue(key: str):
    with store() as db:
        result = advance(db, get(db, key), True)
    if result["scheduled"]:
        project_store.signal()
    return result


@router.get("/catalog/spaces")
def spaces():
    return project_catalog.visible()


@router.get("/catalog/info")
def info():
    with store() as db:
        p = configured(db)
        name, role = governance.identity.get()
        if not any(r["id"] == p["project"] for r in project_catalog.visible()):
            raise HTTPException(403, "项目未授权")
        if blocked(db, p) and role != "admin":
            raise HTTPException(403, "素材或项目已撤回")
        return dict(
            title=p.get("title", p["project"]),
            brief=p["brief"],
            brand=p.get("brand", ""),
            assistants=p.get("assistants", {}),
            review_at=p.get("review_at", 1001),
            sources=[d["id"] for d in authorized_docs(p)],
            profiles=list(p["templates"]),
            points={k: t["points"] for k, t in p["templates"].items()},
            review_checks=[c for c in p.get("checks", []) if c["name"] == "review"],
            titles={k: v["title"] for k, v in p["templates"].items()},
            docs={d["id"]: d["source"] for d in authorized_docs(p)},
            tools=p["tools"],
            expected=catalog(p)["expected"],
        )


class Assistant(BaseModel, extra="forbid"):
    name: str = Field(min_length=1, max_length=32)
    expected: str
    profiles: list[str] = Field(min_length=1)
    sources: list[str] = Field(min_length=1)
    tools: list[str] = Field(min_length=1)
    model: str = ""
    review: bool = True
    review_model: bool = False
    branches: dict[str, str] = Field(default_factory=dict)
    stages: list[str] = Field(default_factory=lambda: ["search", "inspect", "focus"])
    transitions: bool = False


def validate_flow(db, p, body):
    if not p["active"] or blocked(db, p):
        raise HTTPException(403, "项目已撤回")
    if catalog(p)["expected"] != body.expected:
        raise HTTPException(409, "配置已更新")
    if sorted(body.stages) != ["focus", "inspect", "search"]:
        raise HTTPException(422, "三个检查节点都需保留且只能出现一次")
    if not body.name.strip() or not set(body.profiles) <= p["templates"].keys():
        raise HTTPException(422, "请选择已发布用途")
    if not set(body.branches) <= set(body.profiles) or not set(
        body.branches.values()
    ) <= {"draft", "review", "inherit"}:
        raise HTTPException(422, "分支只能限制已选用途")
    if not {"inspect", "search"} <= set(body.tools) <= set(p["tools"]):
        raise HTTPException(403, "工具范围无效")
    if not set(body.sources) <= {d["id"] for d in authorized_docs(p)} or any(
        not set(p["templates"][k]["sources"]) <= set(body.sources)
        for k in body.profiles
    ):
        raise HTTPException(403, "知识范围与用途不匹配")
    if body.model and body.model not in enabled_models(db):
        raise HTTPException(422, "请先注册模型")
    cfg = body.model_dump(exclude={"name", "expected"})
    return cfg, project_versions.dry_run(p, cfg, authorized_docs(p))


def publish_flow(db, p, body):
    cfg, _ = validate_flow(db, p, body)
    agents = {**p.get("assistants", {}), body.name: cfg}
    project_versions.apply(
        db, p, version(p), agents, governance.identity.get()[0], "发布 " + body.name
    )
    audit(db, p["project"], "assistant:" + body.name)
    return catalog(configured(db))


@router.put("/catalog/assistant")
def register(body: Assistant):
    # V12 clients retain a single transactional validate-and-publish operation.
    with store() as db:
        return publish_flow(db, admin(db), body)


@router.get("/catalog/versions")
def versions():
    with store() as db:
        p = admin(db)
        return project_versions.history(db, p, governance.identity.get()[0])


@router.post("/catalog/versions/test")
def test_flow(body: Assistant):
    with store() as db:
        p = admin(db)
        cfg, results = validate_flow(db, p, body)
        key = project_versions.stage(
            db, governance.identity.get()[0], body.expected, body.name, cfg
        )
        audit(db, p["project"], "tested:" + body.name)
        return dict(id=key, results=results)


@router.post("/catalog/versions/publish/{key}")
def publish_draft(key: str):
    with store() as db:
        p = admin(db)
        row = db.execute(
            "SELECT * FROM flow_drafts WHERE id=? AND actor=?",
            (key, governance.identity.get()[0]),
        ).fetchone()
        if not row:
            raise HTTPException(409, "草稿已更新，请重新试跑")
        return publish_flow(
            db,
            p,
            Assistant(
                name=row["name"], expected=row["expected"], **json.loads(row["config"])
            ),
        )


class Restore(BaseModel, extra="forbid"):
    expected: str
    target: int = Field(ge=0)


@router.post("/catalog/versions/restore")
def restore_flow(body: Restore):
    with store() as db:
        p = admin(db)
        if not p["active"] or blocked(db, p):
            raise HTTPException(403, "项目已撤回")
        row = db.execute(
            "SELECT * FROM releases WHERE seq=? AND policy=?",
            (body.target + 1, project_versions.base(p)),
        ).fetchone()
        if not row or body.expected != catalog(p)["expected"]:
            raise HTTPException(409, "配置或授权版本已变化")
        agents = json.loads(row["body"])
        for name, cfg in agents.items():
            validate_flow(db, p, Assistant(expected=body.expected, name=name, **cfg))
        project_versions.apply(
            db,
            p,
            version(p),
            agents,
            governance.identity.get()[0],
            f"恢复 V{body.target}",
        )
        audit(db, p["project"], f"restore:{body.target}")
        return catalog(configured(db))


def reviewer(db):
    p = configured(db)
    name, role = governance.identity.get()
    if (
        role != "reviewer"
        or name not in p.get("reviewers", [])
        or p["space"] != workspace.scope.get()
        or not p["active"]
        or blocked(db, p)
    ):
        raise HTTPException(403, "没有项目审批权限")
    return p, name


@router.get("/reviews/open")
def inbox():
    with store() as db:
        p, name = reviewer(db)
        rows = db.execute(
            "SELECT id,owner,plan FROM previews WHERE (rev=? OR rev IN (SELECT previous FROM releases WHERE policy=? UNION SELECT previous FROM template_pins WHERE source=?)) AND status='review' AND owner<>? ORDER BY rowid LIMIT 50",
            (version(p), project_versions.base(p), source_version(), name),
        )
        return [
            dict(id=r["id"], owner=r["owner"], plan=json.loads(r["plan"]))
            for r in rows
            if project_knowledge.valid(p, json.loads(r["plan"]))
        ]


class Vote(BaseModel, extra="forbid"):
    approved: bool
    note: str = Field(min_length=1, max_length=240)


@router.post("/reviews/{key}/vote")
def vote(key: str, body: Vote):
    with store() as db:
        p, name = reviewer(db)
        row = db.execute(
            "SELECT owner,plan FROM previews WHERE id=? AND (rev=? OR rev IN (SELECT previous FROM releases WHERE policy=? UNION SELECT previous FROM template_pins WHERE source=?)) AND status='review'",
            (key, version(p), project_versions.base(p), source_version()),
        ).fetchone()
        if not row or not body.note.strip():
            raise HTTPException(409, "请核对审批版本和意见")
        project_knowledge.require(p, json.loads(row["plan"]))
        if row["owner"] == name:
            raise HTTPException(403, "不可自行审批")
        db.execute(
            "INSERT INTO decisions VALUES(?,?,?,?)",
            (key, name, int(body.approved), body.note),
        )
        state = "queued" if body.approved else "rejected"
        db.execute("UPDATE previews SET status=? WHERE id=?", (state, key))
        audit(db, key, "approved" if body.approved else "rejected")
        if body.approved:
            schedule(db, key)
    if body.approved:
        project_store.signal()
    return dict(status=state)


def enabled_models(db):
    routes = model_gateway.routes()
    registered = [
        r["alias"]
        for r in db.execute("SELECT alias,route FROM registered_models")
        if r["alias"] in routes and r["route"] == encode(routes[r["alias"]])
    ]
    if set(registered) & set(settings().get("routing", {}).get("units", {})):
        registered.append("auto")
    return registered


@router.get("/catalog/models")
def models():
    with store() as db:
        p = admin(db)
        rows = db.execute(
            "SELECT usage,estimate FROM inference WHERE project=?", (p["project"],)
        ).fetchall()
        entries = [e for row in rows for e in json.loads(row["usage"])]
        from decimal import Decimal

        return dict(
            available=list(model_gateway.routes()),
            registered=enabled_models(db),
            budget=project_controls.balance(db, p),
            calls=len(entries),
            tokens=sum((r["input"] or 0) + (r["output"] or 0) for r in entries),
            unpriced=sum(r["estimate"] is None for r in rows),
            estimated=str(
                sum(Decimal(r["estimate"]) for r in rows if r["estimate"] is not None)
            ),
        )


@router.post("/catalog/models/{alias}")
def probe(alias: str):
    with store() as db:
        p = admin(db)
        if alias == "auto":
            raise HTTPException(422, "auto 是自动选择模式")
        route = model_gateway.routes().get(alias)
        if not route:
            raise HTTPException(404, "未配置模型别名")
    usage = []
    start = time.monotonic()
    try:
        model_gateway.generate(alias, "选择 ready 以核对本地服务", ["ready"], usage)
    except model_gateway.ModelError:
        with store() as db:
            audit(db, p["project"], "probe_failed:" + alias)
        raise HTTPException(503, "模型探测失败") from None
    with store() as db:
        admin(db)
        db.execute(
            "INSERT INTO registered_models VALUES(?,?) ON CONFLICT(alias) DO UPDATE SET route=excluded.route",
            (alias, encode(route)),
        )
        db.execute(
            "INSERT INTO inference VALUES(?,?,?,?,?)",
            (
                p["project"],
                governance.identity.get()[0],
                uuid.uuid4().hex,
                encode(usage),
                preview_planner.estimate(usage, p.get("prices", {})),
            ),
        )
        audit(db, p["project"], "probe_ok:" + alias)
    return dict(ready=True, elapsed_ms=round((time.monotonic() - start) * 1000))


@router.get("/assets/list")
def assets():
    with store() as db:
        p = admin(db)
        rows = db.execute(
            "SELECT id,receipt,plan FROM previews WHERE (rev=? OR rev IN (SELECT previous FROM releases WHERE policy=? UNION SELECT previous FROM template_pins WHERE source=?)) AND status='done' ORDER BY rowid DESC LIMIT 100",
            (version(p), project_versions.base(p), source_version()),
        )
        return dict(
            active=not bool(blocked(db, p)),
            photo=p["asset"],
            license=p["license"],
            documents=[dict(id=d["id"], title=d["source"]) for d in authorized_docs(p)],
            videos=[
                dict(id=r["id"], digest=json.loads(r["receipt"])["sha256"])
                for r in rows
                if project_knowledge.valid(p, json.loads(r["plan"]))
            ],
        )


@router.post("/assets/{asset}/revoke")
def withdraw(asset: str):
    with store() as db:
        p = admin(db)
        if asset != p["asset"]:
            raise HTTPException(404, "未知授权")
        db.execute(
            "INSERT INTO blocked_assets VALUES(?) ON CONFLICT DO NOTHING", (asset,)
        )
        audit(db, p["project"], "withdraw:" + asset)
        return dict(active=False)


@router.get("/catalog/health")
def queue_health():
    with store() as db:
        admin(db)
        return project_health.snapshot(db)


@router.get("/catalog/outcomes")
def outcomes():
    """All saved plans in the authorized project, across revisions, without media."""
    from collections import Counter
    from statistics import median

    with store() as db:
        admin(db)
        operations = project_controls.operations(db)
        feedback_counts = Counter(
            "accepted"
            if x["category"] == "accepted"
            else "resolved"
            if x["resolution"]
            else "open"
            for x in db.execute("SELECT category,resolution FROM feedback")
        )
        counts = Counter()
        durations = []
        retries = points = 0
        for r in db.execute("SELECT status,attempt,receipt FROM previews"):
            counts[r["status"]] += 1
            if r["attempt"] > 1:
                retries += 1
            if r["status"] == "done":
                receipt = json.loads(r["receipt"])
                durations.append(receipt["render_ms"])
                points += receipt["points"]
    total = sum(counts.values())
    returns = counts["rework"] + counts["rejected"]
    closed = returns + counts["done"] + counts["failed"]
    return dict(
        operations=operations,
        feedback=dict(feedback_counts),
        total=total,
        done=counts["done"],
        closed=closed,
        returned=returns,
        failed=counts["failed"],
        pending=total - closed,
        retried=retries,
        points=points,
        median_render_ms=median(durations) if durations else None,
        delivery_rate=round(counts["done"] * 100 / closed, 1) if closed else None,
        return_rate=round(returns * 100 / closed, 1) if closed else None,
    )


def media_options(p):
    return [k for k in project_media.available() if k in p.get("media", [])]


class Feedback(BaseModel, extra="forbid"):
    category: Literal["accepted", "copy", "image", "video", "source"]
    note: str = Field(default="", max_length=250)


@router.post("/{key}/feedback")
def feedback(key: str, body: Feedback):
    with store() as db:
        row = get(db, key)
        if row["status"] != "done":
            raise HTTPException(409, "交付后才能评价")
        note = body.note.strip()
        if body.category != "accepted" and not note:
            raise HTTPException(422, "请填写需要修改的地方")
        if not db.execute(
            "INSERT INTO feedback(job,category,note,at) VALUES(?,?,?,?) ON CONFLICT DO NOTHING",
            (key, body.category, note, time.time()),
        ).rowcount:
            raise HTTPException(409, "已经提交过反馈")
        if project_trial.incident(
            db,
            source_version(),
            governance.identity.get()[0],
            json.loads(row["plan"]),
            body.category,
        ):
            audit(db, key, "trial:auto_stop")
        audit(db, key, "feedback:" + body.category)
        return view(db, row)


@router.get("/catalog/feedback")
def issues():
    with store() as db:
        p = admin(db)
        if blocked(db, p) or not p["active"]:
            raise HTTPException(403, "项目或素材已撤回")
        return [
            dict(x)
            for x in db.execute(
                "SELECT job,category,note FROM feedback WHERE category!='accepted' AND resolution IS NULL ORDER BY at LIMIT 50"
            )
        ]


class Remedy(BaseModel, extra="forbid"):
    action: str = Field(min_length=1, max_length=250)


@router.post("/catalog/feedback/{key}")
def resolve(key: str, body: Remedy):
    with store() as db:
        p = admin(db)
        if blocked(db, p) or not p["active"]:
            raise HTTPException(403, "项目或素材已撤回")
        if not body.action.strip():
            raise HTTPException(422, "请填写处理记录")
        if not db.execute(
            "UPDATE feedback SET resolution=? WHERE job=? AND category!='accepted' AND resolution IS NULL",
            (body.action.strip(), key),
        ).rowcount:
            raise HTTPException(409, "未找到待处理反馈")
        audit(db, key, "resolved")
    return dict(resolved=True)


@router.post("/{key}/draft/{kind}")
def draft_media(key: str, kind: str):
    with store() as db:
        row = get(db, key)
        if row["status"] != "done" or kind not in media_options(settings()):
            raise HTTPException(403, "仅允许为已交付任务制作已授权的候选稿")
        plan = json.loads(row["plan"])
        source = row["video"] if kind == "export" else paths()[0].read_bytes()
        expected = (
            json.loads(row["receipt"])["sha256"]
            if kind == "export"
            else plan["check"]["asset"]
        )
        if digest(source) != expected:
            raise HTTPException(409, "素材已变化")
        claim = uuid.uuid4().hex
        if not db.execute(
            "INSERT INTO drafts(job,kind,started,provider) VALUES(?,?,?,?) ON CONFLICT(job,kind) DO UPDATE SET provider=excluded.provider,started=excluded.started WHERE drafts.data IS NULL AND drafts.started<?",
            (key, kind, time.time(), claim, time.time() - 240),
        ).rowcount:
            if db.execute(
                "SELECT 1 FROM drafts WHERE job=? AND kind=? AND data IS NOT NULL",
                (key, kind),
            ).fetchone():
                return dict(ready=True)
            raise HTTPException(409, "已提交，请稍后查看")
        audit(db, key, "draft:" + kind)
    try:
        data, provider = project_media.submit(kind, source, plan["lines"])
    except Exception:
        with store() as db:
            db.execute(
                "DELETE FROM drafts WHERE job=? AND kind=? AND provider=?",
                (key, kind, claim),
            )
            audit(db, key, "draft_failed:" + kind)
        raise HTTPException(503, "制作未完成，请检查本机服务，原交付保持不变") from None
    with store() as db:
        get(db, key)
        if kind not in media_options(settings()):
            raise HTTPException(403, "项目已停用该服务")
        if not db.execute(
            "UPDATE drafts SET data=?,sha=?,provider=? WHERE job=? AND kind=? AND provider=?",
            (data, digest(data), provider, key, kind, claim),
        ).rowcount:
            raise HTTPException(409, "本次制作已超时")
        audit(db, key, "draft_ready:" + kind)
    return dict(ready=True)


@router.get("/{key}/draft/{kind}")
def read_draft(key: str, kind: str):
    with store() as db:
        get(db, key)
        if kind not in settings().get("media", []):
            raise HTTPException(403, "项目未授权")
        row = db.execute(
            "SELECT data,sha FROM drafts WHERE job=? AND kind=?", (key, kind)
        ).fetchone()
        if not row or not row["data"] or digest(row["data"]) != row["sha"]:
            raise HTTPException(404, "暂无候选稿")
        return Response(
            content=row["data"],
            media_type="image/png" if kind in ("color", "cover") else "video/mp4",
            headers={"Cache-Control": "no-store"},
        )


@router.get("/catalog/checks")
def checks():
    with store() as db:
        p = admin(db)
        if blocked(db, p) or not p["active"]:
            raise HTTPException(403, "授权已撤回")
        return [
            dict(x)
            for x in db.execute(
                "SELECT f.job,f.category,c.revision,c.passed,c.detail,c.policy FROM feedback f LEFT JOIN checks c ON f.job=c.job WHERE f.resolution IS NOT NULL ORDER BY f.at DESC,c.revision DESC LIMIT 100"
            )
        ]


@router.post("/catalog/checks/{key}")
def replay(key: str):
    with store() as db:
        p = admin(db)
        if blocked(db, p) or not p["active"]:
            raise HTTPException(403, "授权已撤回")
        rev = version(p)
        row = db.execute(
            "SELECT f.category,p.plan,p.video FROM feedback f JOIN previews p ON f.job=p.id WHERE f.job=? AND f.resolution IS NOT NULL AND p.status='done'",
            (key,),
        ).fetchone()
        if not row:
            raise HTTPException(409, "需先处理已交付任务的反馈")
    ok, detail = project_controls.check(
        row["category"],
        json.loads(row["plan"]),
        dict(p, documents=authorized_docs(p)),
        row["video"],
        paths()[0],
    )
    with store() as db:
        current = admin(db)
        if (
            blocked(db, current)
            or rev != version(current)
            or p.get("knowledge") != current.get("knowledge")
        ):
            raise HTTPException(409, "授权或策略已变更")
        n = db.execute(
            "SELECT COALESCE(MAX(revision),0)+1 AS next FROM checks WHERE job=?", (key,)
        ).fetchone()["next"]
        db.execute(
            "INSERT INTO checks VALUES(?,?,?,?,?,?,?)",
            (key, n, rev, row["category"], int(ok), detail, time.time()),
        )
        audit(db, key, "check:" + str(n))
    return dict(passed=ok, detail=detail, revision=n)


def once():
    worked = False
    for p in project_catalog.catalog():
        scope = workspace.scope.set(p["space"])
        active = project_catalog.selected.set(p["project"])
        try:
            worked = process_project() or worked
        except Exception:
            logging.exception("Project worker failed for %s", p["project"])
        finally:
            workspace.scope.reset(scope)
            project_catalog.selected.reset(active)
    return worked


def process_project():

    ctx = workspace.scope.set(settings()["space"])
    try:
        with store() as db:
            row = db.execute(
                """SELECT q.id,p.owner FROM queue q JOIN previews p ON p.id=q.id
                WHERE q.after<=? AND (p.status IN ('queued','failed') OR (p.status='running' AND p.started<?))
                ORDER BY q.queued LIMIT 1""",
                (time.time(), time.time() - project_health.LEASE_SECONDS),
            ).fetchone()
        if not row:
            return False
        key = row["id"]
        token = governance.identity.set((row["owner"], "submitter"))
        try:
            members = json.loads(os.getenv("WORKFLOW_MEMBERS", "{}"))
            if (
                not members.get(workspace.scope.get(), {})
                .get(row["owner"], {})
                .get("submitter")
            ):
                raise HTTPException(403, "成员权限已变更")
            execute(key)
        except HTTPException as err:
            if err.status_code in (403, 404, 409):
                with store() as db:
                    # Two workers may both see a job before one claims it.
                    current = db.execute(
                        "SELECT status,started FROM previews WHERE id=?", (key,)
                    ).fetchone()
                    if (
                        current
                        and current["status"] == "running"
                        and current["started"]
                        > time.time() - project_health.LEASE_SECONDS
                    ):
                        return False
                    db.execute("DELETE FROM queue WHERE id=?", (key,))
                    db.execute(
                        "UPDATE previews SET status='failed' WHERE id=? AND status!='done'",
                        (key,),
                    )
                    audit(db, key, "blocked")
            elif err.status_code != 503:
                raise
        finally:
            governance.identity.reset(token)
        return True
    finally:
        workspace.scope.reset(ctx)


def worker(stop):
    while not stop.is_set():
        try:
            if once():
                continue
        except Exception:
            logging.exception("Preview worker failed")
        if not project_store.signal(wait=True):
            stop.wait(0.75)


@contextmanager
def background():
    stop = threading.Event()
    thread = threading.Thread(target=worker, args=(stop,), daemon=True)
    thread.start()
    try:
        yield
    finally:
        stop.set()
        thread.join(135)


def active_admin(db):
    p = admin(db)
    if blocked(db, p) or not p["active"]:
        raise HTTPException(403, "项目已撤回")
    return p


@router.post("/{key}/model-review")
def review_delivery(key: str, body: project_review.Request):
    with store() as db:
        row = get(db, key)
        data = project_review.prepare(row, body)
        data["repeat"] = bool(
            db.execute(
                "SELECT 1 FROM model_reviews WHERE job=? AND source=? LIMIT 1",
                (key, source_version()),
            ).fetchone()
        )
        source = source_version()
    result = project_review.run(data, row, paths())
    with store() as db:
        current = get(db, key)
        if (
            source != source_version()
            or current["receipt"] != row["receipt"]
            or current["plan"] != row["plan"]
        ):
            raise HTTPException(409, "交付已变化，请刷新")
        result = project_alerts.apply(db, configured(db), source, key, data, result)
        result = project_corrections.bind(db, row, data, source, result)
        project_review.log(db, key, source, result)
        audit(db, key, "model_review:" + result["state"])
    return result


@router.post("/{key}/corrections")
def correct_review(key: str, body: project_corrections.Correction):
    with store() as db:
        result = project_corrections.submit(db, get(db, key), source_version(), body)
        audit(db, key, "correction_submitted")
        return result


@router.get("/catalog/corrections")
def samples(use: Literal["pending", "train", "evaluation"] = "pending"):
    with store() as db:
        p = active_admin(db)
        rows = list(project_corrections.samples(db, p, source_version(), use))
        if use != "pending":
            audit(db, p["project"], "samples_export:" + use)
        return rows


@router.post("/catalog/corrections/{sample_id}")
def decide_sample(sample_id: str, body: project_corrections.Decision):
    with store() as db:
        p = active_admin(db)
        pending = next(
            project_corrections.samples(db, p, source_version(), "pending", sample_id),
            None,
        )
        if not pending:
            raise HTTPException(409, "样本已处理或依据失效，请刷新")
        if body.use != "rejected":
            other = "evaluation" if body.use == "train" else "train"
            original = project_alerts.normalize(pending["premise"])
            if any(
                project_alerts.normalize(r["premise"]) == original
                for r in project_corrections.samples(db, p, source_version(), other)
            ):
                raise HTTPException(409, "同一原文不能同时用于训练和评测")
        db.execute(
            "UPDATE review_samples SET purpose=? WHERE id=? AND purpose='pending'",
            (body.use, sample_id),
        )
        audit(db, sample_id, "sample:" + body.use)
        return dict(status=body.use)


class AlertAction(BaseModel, extra="forbid"):
    expected: int = Field(strict=True, ge=0)
    action: Literal["train", "canary", "rollback"]
    percent: int = Field(strict=True, default=0)


@router.get("/catalog/alert-model")
def alert_status():
    with store() as db:
        return project_alerts.status(db, active_admin(db), source_version())


@router.post("/catalog/alert-model")
def alert_change(body: AlertAction):
    with store() as db:
        p = active_admin(db)
        out = project_alerts.change(
            db, p, source_version(), body.expected, body.action, body.percent
        )
        audit(db, p["project"], f"alert:{body.action}:{out['version']}:{body.percent}")
        return out


@router.get("/catalog/model-reviews")
def review_metrics():
    with store() as db:
        active_admin(db)
        return project_review.report(db, source_version())


@router.get("/catalog/knowledge")
def knowledge():
    with store() as db:
        return project_knowledge.inventory(db, active_admin(db), source_version())


@router.post("/catalog/knowledge/{mode}")
def change_knowledge(mode: Literal["preview", "apply"], body: project_knowledge.Edit):
    with store() as db:
        p = active_admin(db)
        result = project_knowledge.change(
            db, p, source_version(), governance.identity.get()[0], body, mode == "apply"
        )
        if mode == "apply":
            db.execute("DELETE FROM flow_drafts")
            db.execute("DELETE FROM template_drafts")
            audit(db, p["project"], "knowledge:" + body.action + ":" + body.document)
        return result


@router.post("/clarifications/{key}/abandon")
def abandon(key: str):
    with store() as db:
        owner = authorize(db, configured(db))
        if not db.execute(
            "SELECT 1 FROM requests WHERE id=? AND owner=? AND source=? AND result='uncertain'",
            (key, owner, source_version()),
        ).fetchone():
            raise HTTPException(404, "未找到追问")
        project_followup.close(db, key, "")
        audit(db, key, "abandoned")
        return dict(abandoned=True)


def trial_enabled(p):
    return (
        p["project"]
        in json.loads((ROOT / "business/project_confidence.json").read_text())
        and p["templates"] == settings()["templates"]
    )


@router.get("/catalog/trial")
def trial_report():
    with store() as db:
        p = active_admin(db)
        return project_trial.dashboard(db, source_version(), trial_enabled(p))


@router.post("/catalog/estimate")
def estimate_value(body: project_trial.Inputs):
    with store() as db:
        p = active_admin(db)
        return project_trial.calculate(
            project_trial.dashboard(db, source_version(), trial_enabled(p)), body
        )


@router.post("/catalog/trial")
def switch_trial(body: project_trial.Switch):
    with store() as db:
        p = active_admin(db)
        if body.percent and not trial_enabled(p):
            raise HTTPException(409, "当前项目模板未完成策略评测")
        project_trial.change(db, source_version(), governance.identity.get()[0], body)
        audit(db, p["project"], "trial:" + str(body.percent))
        return project_trial.dashboard(db, source_version(), trial_enabled(p))


@router.get("/catalog/followups")
def followups():
    with store() as db:
        active_admin(db)
        return project_followup.report(db, source_version())


@router.get("/catalog/traces")
def traces():
    with store() as db:
        p = admin(db)
        if blocked(db, p) or not p["active"]:
            raise HTTPException(403, "授权已撤回")
        return project_trace.recent(db, source_version())


@router.get("/catalog/traces/{key}")
def trace(key: str):
    with store() as db:
        p = admin(db)
        if blocked(db, p) or not p["active"]:
            raise HTTPException(403, "授权已撤回")
        return project_trace.detail(db, source_version(), key)


@router.get("/catalog/operations")
def department_operations():
    with store() as db:
        p = admin(db)
    projects = []
    for entry in project_catalog.catalog():
        if entry["space"] != p["space"] or not entry["active"]:
            continue
        with project_store.transaction(entry["project"]) as db:
            projects.append(project_controls.monthly_usage(db, entry))
    path = ROOT / "experiments/preview15/matrix.tsv"
    return dict(
        projects=projects,
        used=sum(r["used"] for r in projects),
        cap=sum(r["cap"] for r in projects),
        benchmark=project_controls.benchmark(path) if path.is_file() else None,
    )


if __name__ == "__main__":
    worker(threading.Event())
