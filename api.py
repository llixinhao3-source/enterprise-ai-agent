from contextlib import contextmanager
import json
import os
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, FastAPI, Header, Query
from fastapi.responses import HTMLResponse, JSONResponse, Response
from pydantic import BaseModel, Field, StrictBool

import agent_catalog
import batches
import budget
import canary
import connector_gateway
import dashboard
import data_center
import delivery_queue
import desk_intent
import diagnosis
import document_analysis
import employee
import file_tools
import governance
import handoff
import handover
import impact
import improvement
import jobqueue
import learning
import library
import media_release
import model_checks
import model_gateway
import model_policy
import dispatch_policy
import monthly
import operations
import planning
import production
import quality
import resource_center
import route_guard
import sample_documents
import service as s
import studio
import strategy
import tool_gateway
import triage
import workflows
import workspace
from access import require, role
from business.registry import catalog

Actor = Annotated[str, Depends(role)]

app = FastAPI()
router = APIRouter(dependencies=[Depends(role)])


class Branch(BaseModel):
    contains: str
    yes: list[str]
    no: list[str]


class RequestBody(BaseModel):
    auto_plan: StrictBool = False
    revision: int | None = None
    thread: str = ""
    branch: Branch | None = None
    extra: list[str] = []
    scenario: str
    text: str

    def payload(self):
        if self.auto_plan:
            planning.check(self.scenario, self.extra, self.branch, self.revision)
        # Preserve pre-6.1 queue idempotency for manual submissions.
        return self.model_dump(exclude=set() if self.auto_plan else {"auto_plan"})


class ResumePoint(BaseModel):
    execution_revision: int | None = Field(default=None, ge=1, strict=True)
    checkpoint: str | None = Field(default=None, max_length=80)


class Decision(ResumePoint):
    approved: StrictBool


@app.exception_handler(budget.BudgetExceeded)
async def blocked(request, error):
    return JSONResponse({"detail": str(error)}, status_code=429)


class BudgetPolicy(BaseModel):
    expected: int
    limit_cny: str
    reserve_cny: str


@router.get("/budget")
def balance():
    with s.database() as db:
        return budget.summary(db)


@router.put("/budget")
def configure_budget(body: BudgetPolicy, actor: Actor):
    require(actor, "admin")
    with s.database() as db:
        return budget.configure(db, body.expected, body.limit_cny, body.reserve_cny)


@app.exception_handler(route_guard.Blocked)
async def inference_blocked(request, error):
    return JSONResponse({"detail": str(error)}, status_code=429,
                        headers={"Retry-After": str(error.retry_after)})


@app.exception_handler(model_gateway.Busy)
async def media_busy(request, error):
    return JSONResponse({"detail": str(error)}, status_code=429)


@app.exception_handler(ValueError)
async def invalid(request, error):
    return JSONResponse({"detail": str(error)}, status_code=409)


@app.get("/", response_class=HTMLResponse)
def home():
    page = (s.ROOT / "desk.html").read_text()
    if os.getenv("PREVIEW_LABS"):
        script=(s.ROOT/"preview_project.js").read_text()+"\n"+(s.ROOT/"project_center.js").read_text()
        page=page.replace("</html>","<script>"+script+"</script></html>")
    if getattr(app.state, "synthetic", False):
        return page.replace(
            "流程工作台</h1>", "流程工作台 <small>模拟数据</small></h1>"
        )
    return page


@router.get("/inbox")
def inbox(actor: Actor, before: int | None = None):
    with s.database() as db:
        return triage.inbox(db, actor, before)


class Routing(BaseModel):
    complex: StrictBool = False
    expected: int = Field(ge=0)
    enabled: StrictBool
    direct: list[str]
    pause: list[str]


class IntentReport(BaseModel, extra="forbid"):
    label: Literal["missed","false_pending","missing_step","question","correct"]


@router.post("/jobs/{job}/intent-report")
def report_intent(job:int, body:IntentReport, actor:Actor):
    require(actor,"submitter")
    with s.database() as db:
        return learning.report(db,job,body.label)


@router.get("/learning/{scene}")
def learning_state(scene:str,actor:Actor,job:int|None=None):
    if actor not in ("reviewer","admin"):
        require(actor,"admin")
    with s.database() as db:
        db.execute("BEGIN")
        return learning.state(db,scene) if job is None else learning.preview(db,scene,job)


class PhraseDecision(BaseModel,extra="forbid"):
    action:Literal["approve","publish","rollback"]
    revision:int=Field(ge=0,strict=True)
    job:int|None=None
    token:str|None=None


@router.put("/learning/{scene}")
def decide_phrase(scene:str,body:PhraseDecision,actor:Actor):
    require(actor,"reviewer" if body.action=="approve" else "admin")
    with s.database() as db:
        return learning.change(db,scene,**body.model_dump())


@router.get("/routing/{scenario}")
def routing(scenario: str, actor: Actor):
    require(actor, "admin")
    if scenario not in s.SCENARIOS:
        raise ValueError("未知场景")
    with s.database() as db:
        return triage.current(db, scenario)


@router.post("/routing/{scenario}/preview")
def preview_routing(scenario: str, body: Routing, actor: Actor):
    require(actor,"admin")
    if scenario not in s.SCENARIOS:
        raise ValueError("未知场景")
    with s.database() as db:
        previous=triage.current(db,scenario)
        if previous["revision"]!=body.expected:
            raise ValueError("规则版本已变化，请重新加载")
    config=triage.candidate(body.enabled,body.direct,body.pause,body.complex)
    return strategy.replay(scenario,previous,{**config,"revision":body.expected+1})


@router.get("/routing/{scenario}/advice")
def routing_advice(scenario: str, actor: Actor):
    require(actor, "admin")
    if scenario not in s.SCENARIOS:
        raise ValueError("未知场景")
    return strategy.recommendations(scenario)


@router.put("/routing/{scenario}")
def save_routing(scenario: str, body: Routing, actor: Actor):
    require(actor, "admin")
    if scenario not in s.SCENARIOS:
        raise ValueError("未知场景")
    with s.database() as db:
        return triage.save(db, scenario, **body.model_dump())


class Followup(BaseModel):
    question: str = Field(min_length=1, max_length=200)


@router.post("/jobs/{job}/refer")
def refer(job: int, body: Followup, actor: Actor):
    require(actor, "reviewer")
    with s.database() as db:
        triage.refer(db, job, body.question)
    return s.inspect_job(job)


@router.get("/scenarios")
def scenarios():
    return {
        k: {
            **v,
            "optional": workflows.RULES["optional"].get(k, []),
            "planner": planning.route(k),
            "action_labels": planning.LABELS.get(k, {}),
        }
        for k, v in s.SCENARIOS.items()
    }


@router.post("/jobs", status_code=201)
def submit(body: RequestBody, actor: Actor):
    require(actor, "submitter")
    return s.inspect_job(s.propose(**body.payload()))


class Feedback(BaseModel):
    expected: int = Field(ge=0)
    label: str
    correction: str = Field(default="", max_length=300)


@router.get("/jobs/{job}/trace")
def trace(job: int):
    with s.database() as db:
        return quality.detail(db, job)


@router.post("/jobs/{job}/feedback")
def submit_feedback(job: int, body: Feedback, actor: Actor):
    require(actor, "reviewer")
    with s.database() as db:
        return quality.feedback(db, job, **body.model_dump())


@router.get("/jobs/{job}")
def status(job: int):
    result = s.inspect_job(job)
    with s.database() as db:
        if outcome := employee.latest(db, job):
            result["outcome"] = outcome
    return result


class ExecutionRequest(BaseModel, extra="forbid"):
    backup: str = Field(default="", pattern=r"^[a-zA-Z0-9_-]{0,48}$")
    protocol: Literal["execution/1"]
    expected: int = Field(ge=0, strict=True)
    target: Literal["server", "desktop"]
    device: str = Field(default="", pattern=r"^[a-zA-Z0-9_-]{0,48}$")


class Manifest(BaseModel, extra="forbid"):
    actions: list[str] = Field(min_length=1, max_length=8)
    units: int = Field(ge=0, strict=True)


class Claim(BaseModel, extra="forbid"):
    protocol: Literal["execution/1"]
    revision: int = Field(ge=1, strict=True)
    device: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,48}$")
    action: Literal["claim"]


class Complete(Claim):
    action: Literal["complete"]
    lease: str = Field(pattern="^[a-f0-9]{48}$")
    fence: int = Field(ge=1, strict=True)
    manifest: Manifest


@router.post("/jobs/{job}/handoff")
def assign(job: int, body: ExecutionRequest, actor: Actor):
    require(actor, "submitter")
    with s.database() as db:
        return handoff.start(
            db, job, body.target, body.device, body.expected, body.backup
        )


@router.post("/jobs/{job}/worker")
def work(
    job: int,
    body: Claim | Complete,
    actor: Actor,
    x_device_key: Annotated[str, Header()],
):
    require(actor, "submitter")
    with s.database() as db:
        return handoff.desktop(db, job, body, x_device_key)


class Clarification(BaseModel):
    answer: str = Field(min_length=1, max_length=4000)


@router.post("/jobs/{job}/clarify")
def clarify(job: int, body: Clarification, actor: Actor):
    require(actor, "submitter")
    return s.clarify(job, body.answer)


class Schedule(ResumePoint, extra="forbid"):
    priority: int = Field(default=0, ge=0, le=2, strict=True)
    preferred: str = Field(default="", pattern=r"^[a-zA-Z0-9_-]{0,48}$")


class Redeliver(ResumePoint, extra="forbid"):
    generation: int = Field(ge=1, strict=True)


@router.post("/jobs/{job}/dispatch")
def schedule(job: int, body: Schedule, actor: Actor):
    require(actor, "reviewer")
    with s.database() as db:
        delivery_queue.enqueue(db, job, body)
    return s.inspect_job(job)


@router.post("/jobs/{job}/redispatch")
def redeliver(job: int, body: Redeliver, actor: Actor):
    require(actor, "reviewer")
    with s.database() as db:
        delivery_queue.reopen(db, job, body)
    return s.inspect_job(job)


@router.get("/dispatch")
def monitor(actor: Actor):
    if actor != "reviewer":
        require(actor, "admin")
    with s.database() as db:
        return delivery_queue.summary(db)


@router.post("/jobs/{job}/decision")
def decision(job: int, body: Decision, actor: Actor):
    require(actor, "reviewer")
    return s.review(job, body.approved, body.execution_revision, body.checkpoint)


CATALOG = catalog(s.SCENARIOS)


class ToolPolicy(BaseModel):
    expected: int = Field(ge=0)
    allowed: list[str] | None
    daily_limit: int | None = Field(strict=True, ge=0, le=1_000_000)


def eligible(name):
    return [
        k
        for k, v in s.SCENARIOS.items()
        if v["tool"] == name or name in workflows.RULES["optional"].get(k, [])
    ]


class ResourcePolicy(BaseModel, extra="forbid"):
    expected: int = Field(ge=0, strict=True)
    cap: int | None = Field(ge=0, le=1000000, strict=True)
    stages: list[str]
    routes: dict[str, str]


@router.get("/resources")
def resources(actor: Actor):
    require(actor, "admin")
    with s.database() as db:
        db.execute("BEGIN")
        data = resource_center.summary(db)
        health = route_guard.snapshot(db)
        return {**data, "inference": health, "dispatch": dispatch_policy.report(db, data, health)}


@router.put("/resources/{subject}")
def save_resources(subject: str, body: ResourcePolicy, actor: Actor):
    require(actor, "admin")
    with s.database() as db:
        resource_center.configure(db, subject, **body.model_dump())
    return resources(actor)


class ToolControls(ToolPolicy, extra="forbid"):
    submitters: list[str] | None
    reviewers: list[str] | None
    timeout_ms: int = Field(strict=True, ge=1, le=60000)


class RegressionCase(BaseModel, extra="forbid"):
    job: int = Field(gt=0, strict=True)
    revision: int = Field(ge=0, strict=True)
    text: str = Field(max_length=240)
    expected: str = Field(max_length=128)


class Diagnosis(RegressionCase):
    period: str = Field(pattern=r"^20[0-9]{2}-(0[1-9]|1[0-2])$")
    status: Literal["done", "failed"]
    feedback: int = Field(ge=0, strict=True)
    case_revision: int = Field(ge=0, strict=True)
    cause: str = Field(max_length=32)


@router.put("/improvement/{scene}/diagnose")
def diagnose(scene: str, body: Diagnosis, actor: Actor):
    require(actor, "admin")
    with s.database() as db:
        diagnosis.review(db, scene, **body.model_dump())
    return {"saved": True}


class Comparison(BaseModel, extra="forbid"):
    variant: Literal["model","prompt"]


class PlannerRelease(BaseModel, extra="forbid"):
    revision: int = Field(ge=0, strict=True)
    action: Literal["promote","rollback"]
    run: int | None = Field(default=None,gt=0,strict=True)


@router.get("/improvement/{scene}")
def improvement_info(scene: str, actor: Actor):
    require(actor,"admin")
    with s.database() as db:
        db.execute("BEGIN")
        return improvement.dashboard(db,scene)


@router.put("/improvement/{scene}/case")
def update_case(scene: str, body: RegressionCase, actor: Actor):
    require(actor,"admin")
    with s.database() as db:
        improvement.save(db,scene,**body.model_dump())
    return improvement_info(scene,actor)


@router.put("/improvement/{scene}/evaluate")
def compare_planners(scene: str, body: Comparison, actor: Actor):
    require(actor,"admin")
    improvement.evaluate(s.database, scene, body.variant)
    return improvement_info(scene,actor)


@router.put("/improvement/{scene}/release")
def change_planner(scene: str, body: PlannerRelease, actor: Actor):
    require(actor,"admin")
    with s.database() as db:
        improvement.publish(db,scene,**body.model_dump())
    return improvement_info(scene,actor)


class Rollout(BaseModel, extra="forbid"):
    action: Literal["start","stop"]
    trial: int | None = Field(default=None, gt=0, strict=True)
    run: int | None = Field(default=None, gt=0, strict=True)
    percent: int = Field(default=0, ge=0, le=99, strict=True)


class Verdict(BaseModel, extra="forbid"):
    trial: int = Field(gt=0, strict=True)
    sample: int = Field(gt=0, strict=True)
    expected: str = Field(max_length=128)


@router.put("/improvement/{scene}/rollout")
def change_rollout(scene: str, body: Rollout, actor: Actor):
    require(actor,"admin")
    with s.database() as db:
        canary.change(db,scene,**body.model_dump())
    return improvement_info(scene,actor)


@router.put("/improvement/{scene}/verdict")
def review_rollout(scene: str, body: Verdict, actor: Actor):
    require(actor,"admin")
    with s.database() as db:
        canary.review(db,scene,**body.model_dump())
    return improvement_info(scene,actor)


@router.get("/operations/impact")
def department_impact(actor: Actor, period: str | None = Query(default=None, pattern=r"^20[0-9]{2}-(0[1-9]|1[0-2])$")):
    require(actor, "admin")
    with s.database() as db:
        db.execute("BEGIN")
        return impact.report(db, period or budget.month())


@router.get("/operations")
def operations_summary(actor: Actor, period: str | None = Query(default=None, pattern=r"^20[0-9]{2}-(0[1-9]|1[0-2])$")):
    require(actor, "admin")
    with s.database() as db:
        db.execute("BEGIN")
        return operations.report(db, period or budget.month())


@router.get("/tool-center")
def tool_center(actor: Actor):
    require(actor, "admin")
    with s.database() as db:
        db.execute("BEGIN")
        return tool_gateway.dashboard(db, eligible, s.SCENARIOS)


@router.put("/tool-center/{name}")
def update_tool(name: str, body: ToolControls, actor: Actor):
    require(actor, "admin")
    with s.database() as db:
        fields = {"submitters", "reviewers", "timeout_ms"}
        return tool_gateway.save(
            db, name, **body.model_dump(exclude=fields), eligible=eligible(name),
            access=body.model_dump(include=fields),
        )


@router.get("/gateways")
def gateways(actor: Actor):
    require(actor, "admin")
    with s.database() as db:
        db.execute("BEGIN")
        slots = db.execute(
            "SELECT count(*) FROM model_slots WHERE expires>strftime('%s','now')"
        ).fetchone()[0]
        return {
            "inference": route_guard.snapshot(db),
            "model_policies": {k: model_policy.current(db, k) for k in s.SCENARIOS},
            "model_metrics": model_policy.metrics(db),
            "production_metrics": production.media_metrics(db),
            "production_routes": {k: production.options(k) for k in s.SCENARIOS},
            "prices": model_policy.rates(),
            "concurrency": model_gateway.limit(),
            "active": slots,
            "routes": model_gateway.routes(),
            "planners": {name: planning.route(name) for name in s.SCENARIOS},
            "tools": {
                name: {**tool_gateway.policy(db, name), "eligible": eligible(name)}
                for name in CATALOG
            },
        }


class PlannerPolicy(BaseModel, extra="forbid"):
    expected: int = Field(ge=0, strict=True)
    simple: str = Field(max_length=128)
    complex_route: str = Field(max_length=128)


@router.put("/gateways/planners/{scenario}")
def set_planner(scenario: str, body: PlannerPolicy, actor: Actor):
    require(actor, "admin")
    if scenario not in s.SCENARIOS or (body.simple and not planning.route(scenario)):
        raise ValueError("请先为场景配置默认规划模型")
    with s.database() as db:
        return model_policy.save(db, scenario, **body.model_dump())


@router.put("/tools/{name}/policy")
def change_policy(name: str, body: ToolPolicy, actor: Actor):
    require(actor, "admin")
    with s.database() as db:
        return tool_gateway.save(db, name, **body.model_dump(), eligible=eligible(name))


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
def toggle(name: str, body: Toggle, actor: Actor):
    require(actor, "admin")
    with s.database() as db:
        workflows.toggle(db, name, body.enabled)
    return tools()


@router.post("/jobs/{job}/retry")
def retry(job: int, actor: Actor, body: ResumePoint | None = None):
    require(actor, "reviewer")
    with s.database() as db:
        workflows.retry(
            db,
            job,
            body.execution_revision if body else None,
            body.checkpoint if body else None,
        )
    return s.inspect_job(job)


@router.get("/dashboard")
def dashboard_view(
    days: Annotated[int, Query(ge=1, le=90)] = 7,
    status: Literal["pending", "held", "failed", "queued"] = "pending",
    offset: Annotated[int, Query(ge=0, le=2147483647)] = 0,
):
    with s.database() as db:
        db.execute("BEGIN")
        return dashboard.report(db, days, status, offset)


@router.get("/report-identity")
def report_identity(actor: Actor):
    department = workspace.scope.get()
    roster = {}
    if actor == "admin" and governance.owner():
        members = json.loads(os.environ["WORKFLOW_MEMBERS"])[department]
        roster = {user: sorted(keys) for user, keys in members.items()}
    return {
        "department": department,
        "member": governance.owner(),
        "role": actor,
        "roster": roster,
    }


@router.get("/overview")
def overview(actor: Actor):
    with s.database() as db:
        recent = db.execute(
            "SELECT id,status FROM jobs WHERE (?='' OR id IN (SELECT job FROM custody WHERE owner=?)) ORDER BY id DESC LIMIT 12",
            (governance.private(), governance.private()),
        ).fetchall()
        return {
            "space": workspace.scope.get(),
            "role": actor,
            "member": governance.owner(),
            "metrics": workflows.stats(db),
            "budget": budget.summary(db),
            "recent": recent,
            "recent_scenes": {
                str(job): scenario
                for job, scenario in db.execute(
                    "SELECT job,scenario FROM plans WHERE job IN (SELECT id FROM jobs WHERE (?='' OR id IN (SELECT job FROM custody WHERE owner=?)) ORDER BY id DESC LIMIT 12)",
                    (governance.private(), governance.private()),
                )
            },
        }


class DeliveryConfig(BaseModel, extra="forbid"):
    scene: str = Field(max_length=48)
    expected: int = Field(strict=True, ge=0)
    action: Literal["check", "save"]
    extra: list[str] = Field(max_length=4)
    approvals: int = Field(strict=True, ge=1, le=10)
    target: int = Field(strict=True, ge=1, le=100)
    samples: int = Field(strict=True, ge=1, le=10000)


@router.get("/solution-delivery")
def delivery_catalog(actor: Actor):
    require(actor, "admin")
    with s.database() as db:
        db.execute("BEGIN")
        return handover.catalog(db)


@router.put("/solution-delivery")
def delivery_check(body: DeliveryConfig, actor: Actor):
    require(actor, "admin")
    with s.database() as db:
        return handover.check(db, **body.model_dump())


class AgentRegistration(BaseModel, extra="forbid"):
    name: str = Field(min_length=1, max_length=40)
    revision: int = Field(ge=1, strict=True)
    expected: int = Field(ge=0, strict=True)
    enabled: StrictBool


@router.get("/agents")
def agents(actor: Actor):
    with s.database() as db:
        db.execute("BEGIN")
        return agent_catalog.catalog(db, actor)


@router.put("/agents/{scene}")
def register_agent(scene: str, body: AgentRegistration, actor: Actor):
    require(actor, "admin")
    with s.database() as db:
        return agent_catalog.register(db, scene, **body.model_dump())


class Version(BaseModel):
    expected: int
    restore: int | None = None
    extra: list[str] = []
    branch: Branch | None = None


@router.get("/versions/{scenario}")
def history(scenario: str):
    with s.database() as db:
        return workspace.versions(db, scenario)


@router.post("/versions/{scenario}")
def save_version(scenario: str, body: Version, actor: Actor):
    require(actor, "admin")
    config = body.model_dump(include={"branch", "extra"})
    with s.database() as db:
        if body.restore is not None:
            config = workspace.get(db, scenario, body.restore)
        s.resolve(scenario, "preview", config["extra"], config["branch"])
        return {
            "revision": workspace.save(
                db, scenario, body.expected, config, body.restore
            )
        }


@router.post("/queue", status_code=202)
def enqueue(
    body: RequestBody,
    actor: Actor,
    idempotency_key: str | None = Header(
        default=None, min_length=1, max_length=128, pattern=r"^[a-zA-Z0-9._:-]+$"
    ),
):
    require(actor, "submitter")
    jobqueue.init()
    return jobqueue.enqueue(body.payload(), idempotency_key)


@router.get("/queue/{key}")
def queue_status(key: str):
    jobqueue.init()
    return jobqueue.status(key)


class BatchRequest(BaseModel):
    items: list[RequestBody] = Field(min_length=1, max_length=100)


@router.post("/batches", status_code=202)
def create_batch(
    body: BatchRequest,
    actor: Actor,
    idempotency_key: str = Header(
        min_length=1, max_length=128, pattern=r"^[a-zA-Z0-9._:-]+$"
    ),
):
    require(actor, "submitter")
    entries = [item.payload() for item in body.items]
    with s.database() as db:
        for item in entries:
            if item["thread"]:
                workspace.recent(db, item["scenario"], item["thread"])
            if item["revision"] is not None:
                if item["extra"] or item["branch"]:
                    raise ValueError("版本任务不可覆盖步骤")
                config = workspace.get(db, item["scenario"], item["revision"])
            else:
                config = {"extra": item["extra"], "branch": item["branch"]}
            s.resolve(item["scenario"], item["text"], config["extra"], config["branch"])
    jobqueue.init()
    with jobqueue.transaction() as sql:
        return batches.create(sql, entries, idempotency_key)


@router.get("/batches")
def recent_batches():
    jobqueue.init()
    with jobqueue.transaction() as sql:
        return batches.recent(sql)


@router.get("/batches/{key}")
def batch_status(key: str):
    jobqueue.init()
    with jobqueue.transaction() as sql:
        return batches.status(sql, key)


@router.post("/batches/{key}/{action}")
def batch_control(key: str, action: str, actor: Actor):
    require(actor, "submitter")
    jobqueue.init()
    with jobqueue.transaction() as sql:
        return batches.control(sql, key, action)


@router.get("/audit")
def audit(actor: Actor, job: int | None = None, before: int | None = None):
    require(actor, "admin")
    with s.database() as db:
        return governance.events(db, job, before)


class Registration(BaseModel, extra="forbid"):
    expected: int = Field(ge=0, strict=True)
    allowed: list[str] = Field(max_length=32)


class FileRequest(BaseModel, extra="forbid"):
    name: str = Field(max_length=64)
    digest: str = Field(pattern="^[0-9a-f]{64}$")
    size: int = Field(ge=1, le=1048576, strict=True)


class FileDecision(BaseModel, extra="forbid"):
    approved: StrictBool


class FileInput(BaseModel, extra="forbid"):
    text: str = Field(min_length=1, max_length=1398104)


@router.get("/file-tools")
def file_catalog(actor: Actor, discover: bool = False):
    if discover:
        require(actor, "admin")
    with s.database() as db:
        return file_tools.catalog(db, discover)


@router.put("/file-tools/{name}")
def enable_file_tool(name: str, body: Registration, actor: Actor):
    require(actor, "admin")
    with s.database() as db:
        return file_tools.register(db, name, body.expected, body.allowed)


@router.post("/jobs/{job}/files")
def propose_file(job: int, body: FileRequest, actor: Actor):
    require(actor, "submitter")
    if body.name not in file_tools.MEDIA and body.size > 65536:
        from fastapi import HTTPException

        raise HTTPException(422, "文本上限 64 KiB")
    with s.database() as db:
        return file_tools.request(db, job, body.name, body.digest, body.size)


@router.post("/jobs/{job}/files/{key}/decision")
def review_file(job: int, key: str, body: FileDecision, actor: Actor):
    require(actor, "reviewer")
    with s.database() as db:
        file_tools.review(db, job, key, body.approved)
    return {"approved": body.approved}


@router.post("/jobs/{job}/files/{key}/run")
def execute_file(job: int, key: str, body: FileInput, actor: Actor):
    require(actor, "submitter")
    with s.database() as db:
        return file_tools.run(db, job, key, body.text)


class Intake(BaseModel, extra="forbid"):
    text: str = Field(min_length=1, max_length=4000)


class ResolveReason(BaseModel, extra="forbid"):
    action: Literal["confirm","edit","cancel"]
    value: str = Field(default="", max_length=32)


@router.post("/jobs/{job}/resolve-reason")
def resolve_reason(job: int, body: ResolveReason, actor: Actor):
    require(actor, "submitter")
    return employee.resolve_reason(job, body.action, body.value.strip())


class ConfirmIntake(Intake):
    confirm_reason: StrictBool = False
    token: str = Field(pattern=r"^[A-Za-z0-9_-]{16,64}$")
    signature: str = Field(pattern=r"^[a-f0-9]{64}$")


class Outcome(BaseModel, extra="forbid"):
    manual: int | None = Field(default=None, ge=0, le=1440, strict=True)
    assisted: int | None = Field(default=None, ge=0, le=1440, strict=True)
    expected: int = Field(ge=0, strict=True)
    resolved: StrictBool
    minutes: int | None = Field(default=None, ge=-1440, le=1440, strict=True)
    note: str = Field(default="", max_length=300)


@router.post("/intake/preview")
def preview_intake(body: Intake, actor: Actor):
    require(actor, "submitter")
    with s.database() as db:
        return employee.preview(db, body.text)


@router.post("/intake/confirm")
def confirm_intake(body: ConfirmIntake, actor: Actor):
    require(actor, "submitter")
    return {"jobs": employee.submit(**body.model_dump())}


@router.post("/jobs/{job}/outcome")
def outcome(job: int, body: Outcome, actor: Actor):
    require(actor, "submitter")
    with s.database() as db:
        return employee.feedback(db, job, **body.model_dump())


class Source(BaseModel, extra="forbid"):
    title: str = Field(min_length=1, max_length=80)
    body: str = Field(min_length=1, max_length=16384)
    department: StrictBool = False


class DepartmentFile(BaseModel, extra="forbid"):
    name: str = Field(min_length=1, max_length=96)
    content: str = Field(min_length=1, max_length=1398104)


class FilePreview(BaseModel, extra="forbid"):
    files: list[DepartmentFile] = Field(min_length=1, max_length=4)


class FilePublication(FilePreview):
    token: str = Field(pattern="^[a-f0-9]{64}$")


class FileRestore(BaseModel, extra="forbid"):
    expected: int = Field(strict=True, ge=1)


@router.get("/library/{scene}/files")
def files_view(scene: str, actor: Actor):
    with s.database() as db:
        db.execute("BEGIN")
        return data_center.view(db, scene, actor in ("admin", "demo"))


class CheckRelease(BaseModel, extra="forbid"):
    action: Literal["promote", "rollback"]
    expected: int = Field(strict=True, ge=0)
    run: int | None = Field(default=None, strict=True, ge=1)


@router.get("/model-checks")
def model_status(actor: Actor):
    require(actor, "admin")
    with s.database() as db:
        db.execute("BEGIN")
        return model_checks.dashboard(db)


@router.post("/model-checks/evaluate")
def compare_models(actor: Actor):
    require(actor, "admin")
    model_checks.evaluate(s.database)
    return model_status(actor)


@router.post("/model-checks/release")
def change_monthly(body: CheckRelease, actor: Actor):
    require(actor, "admin")
    with s.database() as db, db:
        model_checks.release(db, **body.model_dump())
    return model_status(actor)


class MonthQuery(BaseModel, extra="forbid"):
    period: str = Field(pattern="^[0-9]{4}-[0-9]{2}$")
    question: str = Field(default="", max_length=160)


class Assignment(BaseModel, extra="forbid"):
    period: str = Field(pattern="^[0-9]{4}-[0-9]{2}$")
    key: str = Field(min_length=1, max_length=64)
    fingerprint: str = Field(pattern="^[a-f0-9]{64}$")
    assignee: str = Field(min_length=1, max_length=48)


class CaseAction(BaseModel, extra="forbid"):
    expected: int = Field(ge=1, strict=True)
    action: Literal["submit", "return", "close"]
    note: str = Field(default="", max_length=300)


@router.post("/library/{scene}/files/monthly")
def monthly_report(scene: str, body: MonthQuery):
    data_center.rule(scene)
    monthly.shift(body.period, -12)
    view, model, trace = monthly.intent(body.question.strip(), s.database)
    with s.database() as db:
        db.execute("BEGIN")
        return dict(
            **monthly.overview(db, scene, body.period, view, model),
            trace=trace,
            department=workspace.scope.get(),
            requester=governance.owner(),
        )


@router.get("/library/{scene}/files/cases")
def monthly_cases(scene: str):
    with s.database() as db:
        return monthly.cases(db, scene)


@router.post("/library/{scene}/files/cases")
def monthly_assign(scene: str, body: Assignment, actor: Actor):
    require(actor, "admin")
    with s.database() as db, db:
        return monthly.assign(db, scene, **body.model_dump())


@router.post("/library/{scene}/files/cases/{case}")
def monthly_action(scene: str, case: str, body: CaseAction):
    with s.database() as db, db:
        return monthly.advance(db, scene, case, **body.model_dump())


class AnalysisQuestion(BaseModel, extra="forbid"):
    question: str = Field(min_length=1, max_length=160)


@router.post("/library/{scene}/files/analyze")
def analyze_files(scene: str, body: AnalysisQuestion):
    return document_analysis.analyze(files_view(scene, "submitter"), body.question)


@router.get("/library/{scene}/files/examples")
def files_examples(scene: str, actor: Actor, history: bool = False):
    require(actor, "admin")
    return sample_documents.samples(scene, history)


@router.post("/library/{scene}/files/preview")
def files_preview(scene: str, body: FilePreview, actor: Actor):
    require(actor, "admin")
    with s.database() as db:
        return data_center.publish(db, scene, body.files)


@router.post("/library/{scene}/files/publish")
def files_publish(scene: str, body: FilePublication, actor: Actor):
    require(actor, "admin")
    with s.database() as db, db:
        return data_center.publish(db, scene, body.files, body.token)


@router.post("/library/{scene}/files/{source}/restore")
def files_restore(scene: str, source: str, body: FileRestore, actor: Actor):
    require(actor, "admin")
    with s.database() as db, db:
        return data_center.restore(db, scene, source, body.expected)


@router.post("/library/{scene}/files/review")
def files_review(scene: str):
    result = files_view(scene, "submitter")
    report = result["report"]
    actions = report["actions"]
    with s.database() as db:
        model = resource_center.document_model(db, scene)
    selected = next(iter(actions), None)
    origin = "规则"
    trace = None
    if model and len(actions) > 1:
        selected, event = model_checks.call(
            s.database,
            "document_review",
            model,
            "从异常中选一类优先复核，优先处理冲突。仅返回 decision。"
            + json.dumps(report["counts"]),
            list(actions),
        )
        origin = event["model"]
        trace = event["id"]
    return dict(
        **result,
        priority=selected,
        trace=trace,
        advice=actions.get(
            selected, "当前无待复核项" if report["rows"] else "请先导入资料"
        ),
        origin=origin,
    )


class Question(BaseModel, extra="forbid"):
    question: str = Field(min_length=1, max_length=300)
    expected: int = Field(ge=0, strict=True)


@router.get("/library/{scene}")
def library_view(scene: str):
    with s.database() as db:
        db.execute("BEGIN")
        return library.snapshot(db, scene)


@router.post("/library/{scene}/ask")
def ask_library(scene: str, body: Question):
    with s.database() as db:
        return library.ask(db, scene, **body.model_dump())


@router.post("/library/{scene}/sources")
def add_source(scene: str, body: Source, actor: Actor):
    if body.department:
        require(actor, "admin")
    with s.database() as db:
        return library.store(db, scene, **body.model_dump())


@router.delete("/library/{scene}/sources/{source}")
def remove_source(scene: str, source: str, actor: Actor, department: bool = False):
    if department:
        require(actor, "admin")
    with s.database() as db:
        library.remove(db, scene, source, department)
        return {"removed": True}


@router.delete("/library/{scene}/history")
def forget_history(scene: str):
    with s.database() as db:
        library.clear(db, scene)
        return {"cleared": True}


class ProductionRequest(BaseModel, extra="forbid"):
    goal: str = Field(min_length=1, max_length=50)
    digest: str = Field(pattern="^[a-f0-9]{64}$")
    size: int = Field(ge=1, le=1048576, strict=True)
    caption: str = Field(default="", max_length=50)


class MediaBrief(BaseModel, extra="forbid"):
    mode: Literal["auto", "model", "rules"] = "auto"
    priority: Literal["ask", "quality", "cost", "speed"] = "ask"
    text: str = Field(min_length=1, max_length=240)
    digest: str = Field(pattern="^[0-9a-f]{64}$")
    size: int = Field(ge=1, le=1048576, strict=True)
    caption: str = Field(default="", max_length=50)


class MediaConfirmation(MediaBrief):
    revision: str = Field(pattern="^[0-9a-f]{64}$")


@router.post("/jobs/{job}/production/preview")
def preview_media(job: int, body: MediaBrief, actor: Actor):
    require(actor, "submitter")
    with s.database() as db:
        return production.plan(db, job, **body.model_dump())


@router.post("/jobs/{job}/production/confirm")
def confirm_media(job: int, body: MediaConfirmation, actor: Actor):
    require(actor, "submitter")
    with s.database() as db:
        return production.confirm(db, job, **body.model_dump())


class Correction(MediaConfirmation):
    suggestion: str = Field(max_length=32)


class CaseReview(BaseModel, extra="forbid"):
    text: str = Field(max_length=240)
    expected: str = Field(max_length=32)


class Rollout(BaseModel, extra="forbid"):
    expected: int = Field(ge=0, strict=True)
    percent: int = Field(ge=0, le=100, strict=True)
    run: int | None = Field(default=None, ge=1, strict=True)


@router.post("/jobs/{job}/production/correction")
def correct_media(job: int, body: Correction, actor: Actor):
    require(actor, "submitter")
    with s.database() as db:
        return production.correction(db, job, **body.model_dump())


@router.get("/media-release")
def release_status(actor: Actor):
    require(actor, "admin")
    with s.database() as db:
        return media_release.status(db)


@router.post("/media-release/cases/{key}")
def review_case(key: int, body: CaseReview, actor: Actor):
    require(actor, "admin")
    with s.database() as db:
        return media_release.review(db, key, **body.model_dump())


@router.post("/media-release/replay")
def replay_cases(actor: Actor):
    require(actor, "admin")
    with s.database() as db:
        return media_release.replay(db)


@router.post("/media-release/rollout")
def change_release(body: Rollout, actor: Actor):
    require(actor, "admin")
    with s.database() as db:
        return media_release.rollout(db, **body.model_dump())


@router.get("/production/summary")
def production_summary(actor: Actor):
    require(actor, "admin")
    with s.database() as db:
        return production.summary(db)


@router.get("/jobs/{job}/production")
def production_list(job: int):
    with s.database() as db:
        return production.catalog(db, job)


@router.post("/jobs/{job}/production")
def production_new(job: int, body: ProductionRequest, actor: Actor):
    require(actor, "submitter")
    with s.database() as db:
        return production.request(db, job, **body.model_dump())


@router.post("/jobs/{job}/production/{key}/decision")
def production_decide(job: int, key: str, body: FileDecision, actor: Actor):
    require(actor, "reviewer")
    with s.database() as db:
        return production.change(db, job, key, "approve" if body.approved else "reject")


@router.post("/jobs/{job}/production/{key}/submit")
def production_submit(job: int, key: str, body: FileInput, actor: Actor):
    require(actor, "submitter")
    with s.database() as db:
        return production.change(db, job, key, "submit", body.text)


@router.delete("/jobs/{job}/production/{key}")
def production_delete(job: int, key: str, actor: Actor):
    require(actor, "submitter")
    with s.database() as db:
        return production.change(db, job, key, "delete")


class ProductionFeedback(BaseModel, extra="forbid"):
    adopted: StrictBool


@router.post("/jobs/{job}/production/{key}/feedback")
def production_feedback(job: int, key: str, body: ProductionFeedback, actor: Actor):
    require(actor, "submitter")
    with s.database() as db:
        return production.feedback(db, job, key, body.adopted)


@router.get("/jobs/{job}/production/{key}/output")
def production_output(job: int, key: str, actor: Actor):
    require(actor, "submitter")
    with s.database() as db:
        file_tools.context(db, job)
        row = db.execute(
            "SELECT engine,artifact FROM productions WHERE id=? AND job=? AND state='done'",
            (key, job),
        ).fetchone()
        if not row:
            raise ValueError("成品不可用")
        return Response(
            row[1],
            media_type="video/webm" if row[0] == "studio" else "image/png",
            headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"},
        )


@contextmanager
def studio_db(actor, expected):
    require(actor, expected)
    if not governance.owner():
        raise ValueError("业务配置中心仅开放给具名成员")
    with s.database() as db:
        db.executescript(studio.SCHEMA)
        yield db


@router.get("/studio")
def studio_state(actor: Actor):
    with studio_db(actor, actor) as db:
        return studio.state(db, actor)


@router.put("/studio/suggest")
def studio_suggest(body: studio.Utterance, actor: Actor):
    with studio_db(actor, "submitter") as db:
        return studio.suggest(db, body)


@router.put("/studio/preview")
def studio_preview(body: studio.Draft, actor: Actor):
    with studio_db(actor, "admin") as db:
        return studio.check(db, body.spec)


@router.put("/studio/publish")
def studio_publish(body: studio.Draft, actor: Actor):
    with studio_db(actor, "admin") as db:
        return studio.publish(db, body)


@router.put("/studio/restore")
def studio_restore(body: studio.Restore, actor: Actor):
    with studio_db(actor, "admin") as db:
        return studio.publish(db, body)


@router.put("/studio/submit")
def studio_submit(body: studio.Request, actor: Actor):
    with studio_db(actor, "submitter") as db:
        return studio.submit(db, body)


@router.put("/studio/bundle")
def studio_bundle(body: desk_intent.Pair, actor: Actor):
    with studio_db(actor, "submitter") as db:
        return {"jobs": desk_intent.coordinate(db, body)}


@router.put("/studio/withdraw")
def studio_withdraw(body: desk_intent.Withdrawal, actor: Actor):
    with studio_db(actor, "submitter") as db:
        return desk_intent.withdraw(db, body)


@router.put("/studio/lookup")
def studio_lookup(body: studio.Utterance, actor: Actor):
    with studio_db(actor, "submitter") as db:
        return desk_intent.lookup(db, body.text)


@router.get("/studio/usage")
def studio_usage(actor: Actor):
    with studio_db(actor, "submitter") as db:
        return desk_intent.usage(db)


class ConnectorSetting(studio.Strict):
    name: str
    enabled: bool
    revision: int = Field(ge=0)


class ConnectorDelivery(studio.Strict):
    job: int = Field(gt=0)
    expected: int = Field(ge=0, le=3)
    outage: bool = False


@router.put("/studio/register")
def register_connector(body: ConnectorSetting, actor: Actor):
    with studio_db(actor, "admin") as db:
        return connector_gateway.configure(db, **body.model_dump())


class DispatchSetting(studio.Strict):
    action: Literal["enable", "disable", "queue", "urgent", "requeue"]
    version: int = Field(ge=0)
    name: str = ""
    job: int | None = Field(default=None, gt=0)


@router.put("/studio/schedule")
def schedule_connector(body: DispatchSetting, actor: Actor):
    with studio_db(actor, "admin") as db:
        return connector_gateway.scheduler.command(db, **body.model_dump())


@router.put("/studio/deliver")
def deliver_connector(body: ConnectorDelivery, actor: Actor):
    with studio_db(actor, "admin") as db:
        return connector_gateway.deliver(db, **body.model_dump())


@router.put("/studio/vote")
def studio_vote(body: studio.Vote, actor: Actor):
    with studio_db(actor, "reviewer") as db:
        if not db.execute(
            "SELECT 1 FROM context WHERE job=? AND json_extract(payload,'$.studio') IS NOT NULL",
            (body.job,),
        ).fetchone():
            raise ValueError("未找到业务申请")
    return s.review(body.job, body.approved)


app.include_router(router)


if os.getenv("PREVIEW_LABS"):
    import preview_project
    app.include_router(preview_project.router)

    @app.get("/review-cost", response_class=HTMLResponse)
    def public_review_cost():
        return (s.ROOT / "public-demo/review-cost.html").read_text()
