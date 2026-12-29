from fastapi import FastAPI
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, StrictBool
import service as s
from business.registry import catalog

app = FastAPI()


class RequestBody(BaseModel):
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


@app.get("/scenarios")
def scenarios():
    return s.SCENARIOS


@app.post("/jobs", status_code=201)
def submit(body: RequestBody):
    return s.inspect_job(s.propose(body.scenario, body.text))


@app.get("/jobs/{job}")
def status(job: int):
    return s.inspect_job(job)


@app.post("/jobs/{job}/decision")
def decision(job: int, body: Decision):
    return s.review(job, body.approved)


CATALOG = catalog(s.SCENARIOS)


@app.get("/tools")
def tools():
    return CATALOG
