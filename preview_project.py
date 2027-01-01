"""Opt-in, named-member project endpoints. Workers use trusted local configuration."""

import asyncio, threading, logging
import preview_tools, preview_planner
import hashlib, json, os, sqlite3, tempfile, time, uuid
from contextlib import contextmanager
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from access import role
import governance, workspace

ROOT = Path(__file__).resolve().parent
router = APIRouter(prefix="/projects", dependencies=[Depends(role)])


def digest(data):
    return hashlib.sha256(data).hexdigest()


def encode(data):
    return json.dumps(data, ensure_ascii=False, sort_keys=True)


def settings():
    return json.loads(
        Path(
            os.getenv("PREVIEW_POLICY", ROOT / "business/preview_project.json")
        ).read_text()
    )


def configured(db):
    base = settings()
    row = db.execute(
        "SELECT revision,body FROM editions WHERE project=? AND base=? ORDER BY revision DESC LIMIT 1",
        (base["project"], digest(encode(base).encode())),
    ).fetchone()
    if not row:
        return base
    return dict(base, templates=json.loads(row["body"]), edition=row["revision"])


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


@router.put("/config/current")
def publish(body: Edition):
    import re

    with store() as db:
        p = admin(db)
        if catalog(p)["expected"] != body.expected:
            raise HTTPException(409, "配置已更新，请重新读取")
        refs = [
            dict(id=d["id"], quote=d["text"])
            for d in p["documents"]
            if d["space"] == p["space"] and d["project"] == p["project"] and d["active"]
        ]
        terms = set()
        templates = body.model_dump()["templates"]
        for key, t in templates.items():
            if key == "clarify" or not re.fullmatch("[a-z][a-z0-9_]{0,30}", key):
                raise HTTPException(422, "模板标识无效")
            for word in t["terms"]:
                if not word.strip() or len(word) > 24 or word in terms:
                    raise HTTPException(422, "识别词为空或重复")
                terms.add(word)
            if any(k not in t["sources"] or i < 0 for k, i in t["script"]):
                raise HTTPException(422, "分镜必须引用已选来源")
            preview_planner.compose(t, refs)
        rev = p.get("edition", 0) + 1
        db.execute(
            "INSERT INTO editions VALUES(?,?,?,?)",
            (p["project"], digest(encode(settings()).encode()), rev, encode(templates)),
        )
        audit(db, p["project"], "publish:" + str(rev))
        return catalog(configured(db))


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


@contextmanager
def store():
    db = sqlite3.connect(
        workspace.path() + ".preview.db", timeout=5, isolation_level=None
    )
    db.row_factory = sqlite3.Row
    try:
        db.executescript("""CREATE TABLE IF NOT EXISTS previews(
          id TEXT PRIMARY KEY,owner TEXT,token TEXT,plan TEXT,rev TEXT,status TEXT,
          attempt INTEGER DEFAULT 0,started REAL,video BLOB,receipt TEXT,UNIQUE(owner,token));
          CREATE TABLE IF NOT EXISTS events(job TEXT,actor TEXT,event TEXT,at REAL);
          CREATE TABLE IF NOT EXISTS inference(project TEXT,owner TEXT,key TEXT PRIMARY KEY,usage TEXT,estimate TEXT);
          CREATE TABLE IF NOT EXISTS editions(project TEXT,base TEXT,revision INTEGER,body TEXT,PRIMARY KEY(project,base,revision));
          CREATE TABLE IF NOT EXISTS queue(id TEXT PRIMARY KEY, queued REAL, tries INTEGER DEFAULT 0, after REAL DEFAULT 0);
          CREATE TABLE IF NOT EXISTS revoked(project TEXT PRIMARY KEY);""")
        db.execute("BEGIN IMMEDIATE")
        yield db
        db.commit()
    finally:
        db.close()


def audit(db, key, event):
    db.execute(
        "INSERT INTO events VALUES(?,?,?,?)",
        (key, governance.identity.get()[0], event, time.time()),
    )


def authorize(db, p):
    who, position = governance.identity.get()
    if (
        not who
        or position != "submitter"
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
    image = Path(os.environ["PREVIEW_IMAGE"]).resolve()
    return image, Path(os.getenv("PREVIEW_REFERENCE", str(image))).resolve()


def version(p):
    image, ref = paths()
    if (
        digest(image.read_bytes()) != p["asset"]
        or digest(ref.read_bytes()) != p["reference"]
    ):
        raise HTTPException(409, "图片与授权版本不符，请重新核对")
    return digest(encode(p).encode())


def get(db, key):
    p = configured(db)
    owner = authorize(db, p)
    row = db.execute(
        "SELECT * FROM previews WHERE id=? AND owner=?", (key, owner)
    ).fetchone()
    if not row:
        raise HTTPException(404, "未找到本人的任务")
    if row["rev"] != version(p):
        raise HTTPException(409, "资料或授权已变化，请重新提交")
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
        background=os.getenv("PREVIEW_ASYNC") == "1",
        scheduled=bool(
            db.execute("SELECT 1 FROM queue WHERE id=?", (row["id"],)).fetchone()
        ),
    )


class Brief(BaseModel, extra="forbid"):
    text: str = Field(min_length=1, max_length=240)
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
            data = view(db, get(db, existing[0]))
            if data["plan"]["text"] != body.text:
                raise HTTPException(409, "请求号已使用")
            return data
    key = uuid.uuid4().hex

    def meter(rows, estimate):
        with store() as db:
            db.execute(
                "INSERT INTO inference VALUES(?,?,?,?,?)",
                (p["project"], owner, key, encode(rows), estimate),
            )

    t, routing = preview_planner.select(p, body.text, meter)
    with store() as db:
        audit(db, key, "plan:" + routing["via"])
    refs = dispatch(
        key,
        "search",
        space=p["space"],
        project=p["project"],
        query=t.get("query", body.text),
        documents=p["documents"],
    )
    lines, refs = preview_planner.compose(t, refs)
    image, ref = paths()
    report = dispatch(key, "inspect", reference=str(ref), candidate=str(image))
    if report["asset"] != p["asset"] or report["reference"] != p["reference"]:
        raise HTTPException(409, "素材发生变化")
    status = "pending" if report["state"] == "no_alert" else "rework"
    data = dict(
        project=p["project"],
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
        inserted = db.execute(
            "INSERT OR IGNORE INTO previews(id,owner,token,plan,rev,status) VALUES(?,?,?,?,?,?)",
            (key, owner, body.token, encode(data), rev, status),
        ).rowcount
        if inserted:
            audit(db, key, status)
        else:
            key = db.execute(
                "SELECT id FROM previews WHERE owner=? AND token=?", (owner, body.token)
            ).fetchone()[0]
        row = get(db, key)
        if json.loads(row["plan"])["text"] != body.text:
            raise HTTPException(409, "请求号已使用")
        return view(db, row)


@router.get("/{key}")
def read(key: str):
    with store() as db:
        return view(db, get(db, key))


@router.post("/{key}/confirm")
def confirm(key: str):
    with store() as db:
        row = get(db, key)
        if row["status"] == "rework":
            raise HTTPException(409, "请先返工")
        if row["status"] == "pending":
            db.execute("UPDATE previews SET status='queued' WHERE id=?", (key,))
            audit(db, key, "confirmed")
        return view(db, get(db, key))


@router.post("/{key}/execute")
def execute(key: str):
    with store() as db:
        row = get(db, key)
        if row["status"] == "done":
            return view(db, row)
        if row["status"] not in ("queued", "failed") and not (
            row["status"] == "running" and time.time() - row["started"] > 150
        ):
            raise HTTPException(409, "任务未确认或正在执行")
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
        db.execute("INSERT OR IGNORE INTO revoked VALUES(?)", (p["project"],))
        audit(db, p["project"], "revoked")
    return {"revoked": True}


@router.get("/{key}/file/{kind}")
def file(key: str, kind: str):
    with store() as db:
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
            "SELECT id,status,plan,attempt,receipt FROM previews WHERE owner=? AND rev=? ORDER BY rowid DESC LIMIT 20",
            (owner, version(p)),
        ).fetchall()
        return [
            dict(
                id=r["id"],
                status=r["status"],
                title=json.loads(r["plan"]).get("title", "短片"),
                attempt=r["attempt"],
                points=json.loads(r["receipt"])["points"] if r["receipt"] else 0,
            )
            for r in rows
        ]


@router.post("/{key}/queue")
def enqueue(key: str):
    with store() as db:
        row = get(db, key)
        if row["status"] == "pending":
            db.execute("UPDATE previews SET status='queued' WHERE id=?", (key,))
            audit(db, key, "confirmed")
        if row["status"] == "rework":
            raise HTTPException(409, "需先返工")
        if row["status"] != "done":
            if db.execute(
                "INSERT OR IGNORE INTO queue(id,queued) VALUES(?,?)", (key, time.time())
            ).rowcount:
                audit(db, key, "scheduled")
        return view(db, get(db, key))


def once():
    """Pick one due task. execute() rechecks ownership and claims atomically."""
    ctx = workspace.scope.set(settings()["space"])
    try:
        with store() as db:
            row = db.execute(
                """SELECT q.id,p.owner FROM queue q JOIN previews p ON p.id=q.id
                WHERE q.after<=? AND (p.status IN ('queued','failed') OR (p.status='running' AND p.started<?))
                ORDER BY q.queued LIMIT 1""",
                (time.time(), time.time() - 150),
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
                        and current["started"] > time.time() - 150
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


if __name__ == "__main__":
    worker(threading.Event())
