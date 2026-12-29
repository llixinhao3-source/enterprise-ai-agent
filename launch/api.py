import os

from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, Field, StrictBool, StrictInt

from launch import store, workflow
from launch.pipeline import ROOT, config, run, version

app = FastAPI(title="Listing Lab")
keys = {role: os.getenv("LISTING_" + role.upper()) for role in ("operator", "reviewer")}
if any(keys.values()) and (not all(keys.values()) or len(set(keys.values())) != 2):
    raise RuntimeError("Set two distinct role keys")


def authorize(header, role):
    if keys[role]:
        if header != "Bearer " + keys[role]:
            raise HTTPException(403, "角色不匹配")
    elif header != "Demo " + role:
        raise HTTPException(403, "请切换演示角色")


class Submission(BaseModel):
    sku: str
    request_id: str = Field(min_length=1, max_length=96)


class Decision(BaseModel):
    approve: StrictBool


@app.exception_handler(ValueError)
async def invalid(_, exc):
    return JSONResponse({"detail": str(exc)}, status_code=409)


@app.get("/", response_class=HTMLResponse)
def page():
    return (ROOT / "launch/index.html").read_text()


@app.get("/catalog")
def catalog():
    return {"secure": bool(keys["operator"]), "items": config()["catalog"]}


@app.get("/jobs")
def jobs():
    return store.summary()


@app.get("/jobs/{job}")
def detail(job: int):
    with store.database() as db:
        return store.read(db, job)


@app.post("/jobs")
def create(body: Submission, authorization: str = Header("")):
    authorize(authorization, "operator")
    return store.prepare(body.sku, body.request_id)


@app.post("/jobs/{job}/review")
def decide(job: int, body: Decision, authorization: str = Header("")):
    authorize(authorization, "reviewer")
    return store.review(job, body.approve)


class Edit(BaseModel):
    base: StrictInt
    plan: dict


@app.get("/workflow")
def workflow_versions():
    with store.database() as db:
        return {"versions": workflow.history(db), "limit": config()["limit"]}


@app.post("/workflow/preview")
def preview(body: Edit, authorization: str = Header("")):
    authorize(authorization, "operator")
    cfg = config()
    workflow.validate(body.plan, cfg)
    with store.database() as db:
        if body.base != workflow.history(db)[-1]["revision"]:
            raise ValueError("版本落后，请刷新")
    rows = []
    for item in cfg["catalog"]:
        draft = run(cfg, item["sku"], body.plan)
        rows.append(
            {
                k: draft.get(k)
                for k in ["sku", "trace", "reason", "title", "ms", "retouched"]
            }
        )
    with store.database() as db:
        db.execute(
            "INSERT OR IGNORE INTO previews VALUES (?)",
            (version([cfg, body.base, body.plan]),),
        )
    return rows


@app.post("/workflow/publish")
def publish(body: Edit, authorization: str = Header("")):
    authorize(authorization, "reviewer")
    with store.database() as db:
        cfg = config()
        signature = version([cfg, body.base, body.plan])
        if not db.execute(
            "SELECT 1 FROM previews WHERE signature=?", (signature,)
        ).fetchone():
            raise ValueError("请先试跑当前配置")
        return workflow.publish(db, body.base, body.plan, cfg)
