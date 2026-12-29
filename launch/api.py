import os

from fastapi import FastAPI, Header, HTTPException
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, Field, StrictBool

from launch import store
from launch.pipeline import ROOT, config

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
