"""Opt-in, named-member project endpoints. Workers use trusted local configuration."""

import re
import hashlib, json, os, sqlite3, subprocess, sys, tempfile, time, uuid
from contextlib import contextmanager
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import BaseModel, Field
from access import role
import governance, workspace

ROOT = Path(__file__).resolve().parent
router = APIRouter(prefix="/projects", dependencies=[Depends(role)])
TOOLS = {
    "search": "enterprise-rag-eval/project_search.py",
    "inspect": "jewelry-ai-retouch/project_check.py",
    "render": "ai-video-studio/project_preview.py",
}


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


def invoke(tool, **payload):
    runner = Path(os.environ["PREVIEW_LABS"]).resolve() / TOOLS[tool]
    env = {
        k: os.environ[k]
        for k in ("PATH", "LANG", "PREVIEW_FONT", "TMPDIR", "HOME")
        if k in os.environ
    }
    try:
        result = subprocess.run(
            [os.environ.get("PREVIEW_PYTHON", sys.executable), str(runner)],
            input=encode(payload),
            capture_output=True,
            text=True,
            check=True,
            timeout=110,
            env=env,
        )
        return json.loads(result.stdout)
    except (OSError, subprocess.SubprocessError, ValueError):
        raise HTTPException(503, "专项服务暂不可用，请检查本地环境后重试") from None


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
    p = settings()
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
    )


class Brief(BaseModel, extra="forbid"):
    text: str = Field(min_length=1, max_length=240)
    token: str = Field(min_length=8, max_length=100)


@router.post("/plan")
def plan(body: Brief):
    p = settings()
    with store() as db:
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
    if not re.fullmatch(p["intent"], body.text.strip()):
        raise HTTPException(422, "请核对已登记的商品与时长")
    refs = invoke(
        "search",
        space=p["space"],
        project=p["project"],
        query=body.text,
        documents=p["documents"],
    )
    by_id = {r["id"]: r for r in refs}
    if not set(p["sources"]) <= by_id.keys():
        raise HTTPException(409, "缺少授权依据，暂停制作")
    lines = [by_id[k]["quote"].split("｜")[i] for k, i in p["script"]]
    image, ref = paths()
    report = invoke("inspect", reference=str(ref), candidate=str(image))
    if report["asset"] != p["asset"] or report["reference"] != p["reference"]:
        raise HTTPException(409, "素材发生变化")
    status = "pending" if report["state"] == "no_alert" else "rework"
    data = dict(
        project=p["project"],
        version=p["version"],
        text=body.text,
        lines=lines,
        refs=[by_id[k] for k in p["sources"]],
        check=report,
        license=p["license"],
        points=p["points"],
    )
    with store() as db:
        key = uuid.uuid4().hex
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
        audit(db, key, "running")
        draft = json.loads(row["plan"])
    start = time.monotonic()
    try:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "preview.mp4"
            receipt = invoke(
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
            audit(db, key, "delivered")
            return view(db, get(db, key))
    except Exception:
        with store() as db:
            if db.execute(
                "UPDATE previews SET status='failed' WHERE id=? AND attempt=? AND status='running'",
                (key, attempt),
            ).rowcount:
                audit(db, key, "stopped")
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
