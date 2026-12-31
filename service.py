import hashlib
import json
import os
import subprocess
import sys
from contextlib import closing
from pathlib import Path

import decisions
import delivery_queue
import file_tools
import governance
import improvement
import handoff
import model_gateway
import model_policy
import planning
import production
import quality
import resource_center
import triage
import workflows
import workspace
from evidence import price
from runtime import TOOLS, connect, decide, record

ROOT = Path(__file__).parent
SCENARIOS = json.loads((ROOT / "business/scenarios.json").read_text())


def database():
    return closing(connect(workspace.path()))


class WorkerUnavailable(ValueError):
    """Retryable at the proposal queue boundary."""


def dispatch(role, payload):
    try:
        return _dispatch(role, payload)
    except subprocess.TimeoutExpired as exc:
        if role in ("selector", "reviewer"):
            raise model_gateway.ModelError("模型阶段超时，请人工核实") from exc
        raise WorkerUnavailable("工作进程超时") from exc
    except (subprocess.SubprocessError, OSError, json.JSONDecodeError) as exc:
        if role == "selector" or (role == "reviewer" and os.getenv("LOCAL_MODEL")):
            raise model_gateway.ModelError(
                "模型工作进程未确认结果，请核实后再试"
            ) from exc
        raise WorkerUnavailable(
            f"{role} 工作进程不可用，请检查依赖及本地模型配置"
        ) from exc


def _dispatch(role, payload):
    result = subprocess.run(
        [
            (os.getenv("RAG_PYTHON") or sys.executable)
            if role == "retriever"
            else sys.executable,
            str(ROOT / "worker.py"),
            role,
        ],
        input=json.dumps(payload),
        text=True,
        capture_output=True,
        check=True,
        timeout=100,
    )
    response = json.loads(result.stdout)
    if "model_error" in response:
        raise model_gateway.ModelError(response["model_error"])
    return response


def resolve(scenario, text, extra=(), branch=None):
    if scenario not in SCENARIOS or not 1 <= len(text.strip()) <= 4000:
        raise ValueError("未知流程或无效输入")
    steps = workflows.prepare(scenario, SCENARIOS[scenario]["tool"], extra)
    route = None
    if branch:
        trigger = branch["contains"].strip()
        if not 1 <= len(trigger) <= 40:
            raise ValueError("请输入 1 至 40 字的分支条件")
        options = [branch["yes"], branch["no"]]
        if any(k not in extra for group in options for k in group) or len(
            set(options[0] + options[1])
        ) != sum(map(len, options)):
            raise ValueError("分支必须使用不同的已选步骤")
        matched = trigger in text
        skip = options[int(matched)]
        steps = [pair for pair in steps if pair[0] not in skip]
        route = {
            "contains": trigger,
            "matched": matched,
            "yes": options[0],
            "no": options[1],
            "order": list(extra),
        }
    return steps, route


def metered(role, data):
    active = (
        os.getenv("AGENT_RAG") == "bge-zh"
        if role == "retriever"
        else role == "selector" or bool(os.getenv("LOCAL_MODEL"))
    )
    if active:
        if role in ("selector", "reviewer"):
            model_policy.rates()
        try:
            with model_gateway.admission(database, role):
                return _metered(role, data, True)
        except model_gateway.Busy as exc:
            raise WorkerUnavailable(str(exc)) from exc
    return _metered(role, data, False)


def _metered(role, data, active):
    if not active:
        result = dispatch(role, data)
        result["usage"] = price(result["usage"])
        return result
    with resource_center.track(database, role, data.get("model", "")) as rows:
        result = dispatch(role, data)
        result["usage"] = price(result["usage"])
        rows.extend(result["usage"])
        return result


def propose(
    scenario,
    text,
    extra=(),
    branch=None,
    revision=None,
    thread="",
    request_id=None,
    auto_plan=False,
    parent=None,
    dialogue=None,
    *,
    prepare_only=False,
):
    trace = quality.Trace(database)
    if auto_plan:
        planning.check(scenario, extra, branch, revision)
    with database() as db:
        if revision is not None:
            if extra or branch:
                raise ValueError("版本任务不可覆盖步骤")
            config = workspace.get(db, scenario, revision)
            extra, branch = config["extra"], config["branch"]
        policy69 = model_policy.current(db, scenario) if auto_plan else None
        release = improvement.active(db, scenario) if auto_plan else None
        config63 = triage.current(db, scenario) if auto_plan else None
        memory = workspace.recent(db, scenario, thread)
    steps, route = resolve(scenario, text, extra, branch)
    data = {"policy": SCENARIOS[scenario], "text": text, "scenario": scenario}
    data["memory"] = memory
    data["evidence"] = trace.call(metered, "retriever", data)
    data["plan"] = trace.call(dispatch, "planner", data)
    review = trace.call(metered, "reviewer", data)
    verdict = review["verdict"]
    selection = None
    model_route = None
    usage = data["evidence"]["usage"] + review["usage"]
    intent = decisions.interpret(scenario, data["policy"], text) if auto_plan else None
    audit = None
    if intent and intent["intent"] != "request":
        review["reason"] = intent.get("question", "咨询、暂缓或超出场景范围，未送审")
        verdict = "hold"
    routing = None
    if config63 and config63["enabled"]:
        routing = triage.classify(config63, text, intent, verdict == "pass")
        if (
            routing["path"] == "manual"
            and dialogue
            and not any(t in dialogue["answer"] for t in triage.DEFAULTS["uncertain"])
        ):
            routing.update(path="model", level="medium", reason="补充后由模型复核")
        if routing["path"] in ("stop", "manual", "ask"):
            verdict = "hold"
            if routing["path"] != "ask":
                intent = {**intent, "intent": "pause", "question": None}
                review["reason"] = routing["reason"]
    if auto_plan and verdict == "pass":
        model = planning.route(scenario)
        options = planning.choices(scenario)
        if routing and routing["path"] == "rules":
            choice = next(k for k, v in options.items() if v == intent["extras"])
        else:
            model, model_route = model_policy.select(
                policy69, scenario, text, intent["extras"], dialogue, model
            )
            version = "v1"
            if not dialogue and not model_route:
                model, version = release["model"], release["prompt"]
            result = trace.call(
                metered,
                "selector",
                {
                    "model": model,
                    "prompt_version": version,
                    "text": text,
                    "scenario": scenario,
                    "extras": intent["extras"],
                    "dialogue": dialogue,
                    "goal": data["policy"]["goal"],
                    "source": data["evidence"]["source"]["text"],
                },
            )
            choice = result.get("choice")
            if not isinstance(choice, str) or choice not in options:
                raise ValueError("规划结果不在候选列表中")
            actual = result["usage"][-1]["model"] if result["usage"] else model
            selection = {"model": actual, "choice": choice}
            if not dialogue and not model_route:
                selection.update(prompt=version, release=release["revision"])
            if model != actual:
                selection["alias"] = model
            usage += result["usage"]
        if options[choice] is None:
            verdict = "hold"
            review["reason"] = "规划模型建议暂停，请核实执行意图"
        else:
            steps, _ = resolve(scenario, text, options[choice])
            audit = trace.call(
                dispatch,
                "auditor",
                {
                    "policy": data["policy"],
                    "text": text,
                    "scenario": scenario,
                    "actions": [k for k, _ in steps],
                },
            )
            if not audit["pass"]:
                verdict = "hold"
                review["reason"] = audit["reason"]
    if (
        routing
        and verdict == "hold"
        and routing["path"] in ("model", "rules")
        and audit
        and not audit["pass"]
    ):
        routing.update(path="manual", level="low", reason=audit["reason"])
    context = {
        "trace": trace.finish(),
        "routing": routing,
        "branch": route,
        "revision": revision,
        "thread": thread,
        "memory": memory,
        "reason": review["reason"],
        "citation": data["plan"]["citation"],
        "source": data["evidence"]["source"],
        "method": data["evidence"]["method"],
        "usage": usage,
        "selection": selection,
        "model_route": model_route,
        "intent": intent,
        "question": (intent or {}).get("question"),
        "audit": audit,
        "parent": parent,
    }
    action = data["plan"]["tool"]
    if action not in TOOLS or action != data["policy"]["tool"]:
        raise ValueError("动作不匹配")
    prepared = (text, action, verdict, (scenario, steps), context, request_id)
    if prepare_only:
        return prepared
    with database() as db:
        return record(db, *prepared)


def inspect_job(job):
    with database() as db:
        row = db.execute(
            "SELECT body,action,status,result FROM jobs WHERE id=?", (job,)
        ).fetchone()
        if not row:
            raise ValueError("找不到任务")
        log = db.execute(
            "SELECT agent,detail FROM events WHERE job=? ORDER BY rowid", (job,)
        )
        history = workflows.history(db, job)
        follow = db.execute(
            "SELECT question FROM followups WHERE job=?", (job,)
        ).fetchone()
        if follow:
            history["context"]["question"] = follow[0]
        children = []
        if (history.get("context") or {}).get("routing"):
            children = [
                r[0]
                for r in db.execute(
                    "SELECT job FROM context WHERE json_extract(payload,'$.parent')=? ORDER BY job",
                    (job,),
                )
            ]
        return dict(
            delivery=delivery_queue.info(db, job),
            execution=handoff.view(handoff.packet(db, job)),
            children=children,
            id=job,
            approval=governance.snapshot(db, job),
            production=production.catalog(db, job)
            if row[2] == "done" and governance.snapshot(db, job)["compatible"]
            else None,
            file_checks=file_tools.history(db, job) if row[2] == "done" else [],
            text=row[0],
            action=row[1],
            status=row[2],
            result=row[3],
            events=[list(event) for event in log],
            **history,
        )


def clarify(job, answer):
    source = inspect_job(job)
    ctx = source.get("context") or {}
    if source["status"] != "held" or not ctx.get("question") or not answer.strip():
        raise ValueError("需要待补充的原单和具体回答")
    if (
        not source["approval"]["compatible"]
        or source["approval"]["owner"] != governance.owner()
    ):
        raise ValueError("请使用原提交身份补充")
    text = source["text"] + "\n补充：" + answer.strip()
    key = f"clarify:{job}:" + hashlib.sha256(text.encode()).hexdigest()
    with database() as db:
        prior = db.execute(
            "SELECT job FROM receipts WHERE request=?", (key,)
        ).fetchone()
    if prior:
        return inspect_job(prior[0])
    return inspect_job(
        propose(
            source["scenario"],
            text,
            thread=ctx["thread"],
            auto_plan=True,
            parent=job,
            dialogue={
                "question": ctx["question"],
                "original": source["text"],
                "answer": answer.strip(),
            },
            request_id=key,
        )
    )


def review(job, approved, revision=None, checkpoint=None):
    with database() as db:
        decide(db, job, approved, revision, checkpoint)
    return inspect_job(job)
