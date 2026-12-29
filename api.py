from fastapi import FastAPI, Depends, APIRouter
from access import role, require
import workflows
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, StrictBool
import service as s
from business.registry import catalog

app = FastAPI()
router = APIRouter(dependencies=[Depends(role)])


class Branch(BaseModel):
    contains: str
    yes: list[str]
    no: list[str]


class RequestBody(BaseModel):
    branch: Branch | None = None
    extra: list[str] = []
    scenario: str
    text: str


class Decision(BaseModel):
    approved: StrictBool


@app.exception_handler(ValueError)
async def invalid(request, error):
    return JSONResponse({"detail": str(error)}, status_code=409)


@app.get("/", response_class=HTMLResponse)
def home():
    return (s.ROOT / "desk.html").read_text()


@router.get("/scenarios")
def scenarios():
    return {
        k: dict(v, optional=workflows.RULES["optional"].get(k, []))
        for k, v in s.SCENARIOS.items()
    }


@router.post("/jobs", status_code=201)
def submit(body: RequestBody, actor=Depends(role)):
    require(actor, "submitter")
    return s.inspect_job(
        s.propose(
            body.scenario,
            body.text,
            body.extra,
            body.branch.model_dump() if body.branch else None,
        )
    )


@router.get("/jobs/{job}")
def status(job: int):
    return s.inspect_job(job)


@router.post("/jobs/{job}/decision")
def decision(job: int, body: Decision, actor=Depends(role)):
    require(actor, "reviewer")
    return s.review(job, body.approved)


CATALOG = catalog(s.SCENARIOS)


@router.get("/tools")
def tools():
    with s.database() as db:
        off = workflows.disabled(db)
    return {
        k: dict(v, enabled=k not in off, units=workflows.RULES["units"].get(k, 1))
        for k, v in CATALOG.items()
    }


class Toggle(BaseModel):
    enabled: StrictBool


@router.put("/tools/{name}")
def toggle(name: str, body: Toggle, actor=Depends(role)):
    require(actor, "admin")
    with s.database() as db:
        workflows.toggle(db, name, body.enabled)
    return tools()


@router.post("/jobs/{job}/retry")
def retry(job: int, actor=Depends(role)):
    require(actor, "reviewer")
    with s.database() as db:
        workflows.retry(db, job)
    return s.inspect_job(job)


@router.get("/overview")
def overview(actor=Depends(role)):
    with s.database() as db:
        recent = db.execute(
            "SELECT id,status FROM jobs ORDER BY id DESC LIMIT 12"
        ).fetchall()
        return dict(role=actor, metrics=workflows.stats(db), recent=recent)


app.include_router(router)
