import hashlib
import json
import os
import subprocess
import sys
import uuid
from contextlib import closing
from pathlib import Path

import canary
import collaboration_check
import confirmation
import decisions
import delivery_queue
import file_tools
import governance
import handoff
import handover
import improvement
import learning
import model_gateway
import model_policy
import dispatch_policy
import planning
import production
import quality
import resource_center
import route_guard
import scheduling
import strategy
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


ROUTED_PROMPT = "v1"


def dispatch(role, payload):
    try:
        return _dispatch(role, payload)
    except subprocess.TimeoutExpired as exc:
        if role in ("selector", "reviewer", "verifier"):
            raise model_gateway.ModelTimeout("模型阶段超时，请人工核实") from exc
        raise WorkerUnavailable("工作进程超时") from exc
    except (subprocess.SubprocessError, OSError, json.JSONDecodeError) as exc:
        if role in ("selector", "verifier") or (role == "reviewer" and os.getenv("LOCAL_MODEL")):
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
        timeout=scheduling.seconds()+2 if role=="verifier" and scheduling.selective() else 100,
    )
    response = json.loads(result.stdout)
    if response.get("timeout") and "model_error" in response:
        raise model_gateway.ModelTimeout(response["model_error"])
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


def metered(role, data, calls=None):
    active = (
        os.getenv("AGENT_RAG") == "bge-zh"
        if role == "retriever"
        else role in ("selector", "verifier") or bool(os.getenv("LOCAL_MODEL"))
    )
    if active:
        if role in ("selector", "reviewer", "verifier"):
            model_policy.rates()
        try:
            with model_gateway.admission(database, role):
                if role in ("selector", "reviewer", "verifier"):
                    alias = os.getenv("LOCAL_MODEL") if role == "reviewer" else data["model"]
                    with route_guard.protect(database, role, alias):
                        return _metered(role, data, True, calls)
                return _metered(role, data, True, calls)
        except model_gateway.Busy as exc:
            raise WorkerUnavailable(str(exc)) from exc
    return _metered(role, data, False)


def _metered(role, data, active, calls=None):
    if not active:
        result = dispatch(role, data)
        result["usage"] = price(result["usage"])
        return result
    call_id = uuid.uuid4().hex
    if calls is not None:
        calls.append(call_id)
    # Inherit the department's existing review permissions and budget.
    stage = "reviewer" if role == "verifier" else role
    with resource_center.track(database, stage, data.get("model", ""), trace=call_id) as rows:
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
    eval_prompt=None,
    confirmed_value=None,
):
    if eval_prompt and not prepare_only:
        raise ValueError("评测不能创建任务")
    delivery = None
    calls = []

    def measured(role, payload):
        return metered(role, payload, calls)

    trace = quality.Trace(database)
    if auto_plan:
        planning.check(scenario, extra, branch, revision)
        if scheduling.selective():
            scheduling.seconds()
    with database() as db:
        if revision is not None:
            if extra or branch:
                raise ValueError("版本任务不可覆盖步骤")
            config = workspace.get(db, scenario, revision)
            extra, branch = config["extra"], config["branch"]
            delivery = config.get("delivery")
            if delivery:
                handover.validate_submit(db, scenario, config)
                requested = handover.choose(scenario, text, extra)
                extra = requested or []
        policy69 = model_policy.current(db, scenario) if auto_plan else None
        release = improvement.active(db, scenario) if auto_plan else None
        config63 = triage.current(db, scenario) if auto_plan else None
        phrase_rev, phrases = learning.active(db,scenario) if auto_plan else (0,{})
        eligible = (
            auto_plan and (os.getenv("AGENT_COORDINATION") == "1" or os.getenv("AGENT_EVIDENCE_FIRST") == "1")
            and not eval_prompt and not config63["revision"] and not config63["enabled"]
            and not release["revision"] and not canary.current(db, scenario)
            and not os.getenv("AGENT_VERIFIER", "").strip()
            and not strategy.risk(text)
        )
        coordinate = eligible and os.getenv("AGENT_COORDINATION") == "1"
        use_grounding = (eligible and scenario in decisions.EVIDENCE["main"]
                         and (coordinate or os.getenv("AGENT_EVIDENCE_FIRST") == "1"))
        form = coordinate and scenario in decisions.COORDINATION["forms"]
        coordinate = coordinate and (form or use_grounding)
        memory = workspace.recent(db, scenario, thread)
    steps, route = resolve(scenario, text, extra, branch)
    data = {"policy": SCENARIOS[scenario], "text": text, "scenario": scenario}
    if use_grounding:
        data["policy"] = decisions.grounded_policy(scenario, data["policy"])
    if confirmed_value:
        if not prepare_only or auto_plan:
            raise ValueError("确认仅适用于受控预览")
        data["policy"] = decisions.acknowledged(data["policy"], confirmed_value)
    data["memory"] = memory
    data["evidence"] = trace.call(measured, "retriever", data)
    data["plan"] = trace.call(dispatch, "planner", data)
    review = trace.call(measured, "reviewer", data)
    verdict = review["verdict"]
    if delivery and requested is None:
        verdict = "hold"
        review["reason"] = "请核对办理意图或版本允许的附加步骤"
    selection = None
    model_route = None
    usage = data["evidence"]["usage"] + review["usage"]
    interpret = decisions.grounded if use_grounding else decisions.interpret
    if form:
        interpret = decisions.coordinated_form
    intent = interpret(scenario, data["policy"], text) if auto_plan else None
    audit = None
    if (
        config63 and config63["enabled"] and config63["revision"] == 0
        and not data["policy"].get("form_required")
        and any(term in text for term in decisions.INTAKE["unsupported"])
    ):
        intent = {"intent": "pause", "extras": []}
    if auto_plan and (use_grounding or os.getenv("AGENT_CONFIRM_INTENT") == "1"):
        suggestion = confirmation.suggest(scenario, data["policy"], text, config63, phrases)
        if suggestion:
            intent = suggestion
            if intent.get("kind") == "双重否定" and os.getenv("AGENT_SEMANTIC_HINT") == "1":
                try:
                    hint = trace.call(measured, "selector", {
                        "model": planning.route(scenario), "intent_check": True,
                        "text": text, "candidate": intent["candidate"],
                    })
                except (model_gateway.ModelError, route_guard.Blocked, WorkerUnavailable):
                    intent["semantic"] = "未取得判断"
                else:
                    usage += hint["usage"]
                    intent["semantic"] = hint["choice"]
    if intent and intent["intent"] != "request":
        review["reason"] = intent.get("question", "咨询、暂缓或超出场景范围，未送审")
        verdict = "hold"
    routing = None
    if use_grounding or form:
        if (not dialogue and intent.get("intent") != "pause"
                and intent.get("field") not in ("missing", "correction")
                and any(w in text for w in triage.DEFAULTS["uncertain"])):
            verdict = "hold"
            review["reason"] = "意图存在不确定表述，请复核人确认"
            intent = {"intent": "pause", "extras": []}
            routing = {"revision": 0, "path": "manual", "level": "low", "reason": review["reason"]}
        elif verdict == "pass":
            routing = {"revision": 0, "path": "rules", "level": "high",
                       "reason": "已核对主动作和附加动作依据"}
        else:
            routing = {"revision": 0, "path": "ask" if intent.get("question") else "stop",
                       "level": "low", "reason": review["reason"]}
    if config63 and (config63["enabled"] or strategy.risk(text) or intent.get("field") in ("description","correction")):
        routing = triage.route(config63, text, intent, verdict == "pass")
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
    if coordinate and verdict == "pass" and routing["path"] == "rules":
        trigger = decisions.complexity(text, intent)
        if trigger:
            routing.update(path="model", level="medium", reason="规划模型核对 · " + trigger,
                           trigger=trigger)
    if auto_plan and verdict == "pass":
        model = planning.route(scenario)
        options = planning.choices(scenario)
        if routing and routing["path"] in ("rules","review"):
            choice = next(k for k, v in options.items() if v == intent["extras"])
        else:
            model, model_route = model_policy.select(
                policy69, scenario, text, intent["extras"], dialogue, model
            )
            if model_route and not eval_prompt and scenario in os.getenv("PLANNER_COST_SCENES", "").split(","):
                comparison = dispatch_policy.choose(policy69, scenario, model_route)
                model = comparison["alias"]
                model_route.update(alias=model, comparison=comparison)
            version = eval_prompt or (release["prompt"] if release["revision"] else ROUTED_PROMPT)
            if not dialogue and not model_route:
                model, version = release["model"], release["prompt"]
            args = {
                "model": model, "prompt_version": version, "text": text,
                "scenario": scenario, "extras": intent["extras"], "dialogue": dialogue,
                "goal": data["policy"]["goal"], "source": data["evidence"]["source"]["text"],
            }
            if coordinate:
                args["draft_review"] = {
                    "prompt": decisions.COORDINATION["review_prompt"],
                    "actions": [decisions.COORDINATION["labels"][scenario]]
                    + [decisions.COORDINATION["extras"][k] for k in intent["extras"]],
                }
            try:
                try:
                    result = trace.call(measured, "selector", args)
                except route_guard.Blocked:
                    if (os.getenv("INFERENCE_ESCALATE_SIMPLE") != "1" or not model_route
                            or model_route["tier"] != "simple"):
                        raise
                    alternate = policy69["complex_route"]
                    if alternate == model or alternate not in model_gateway.routes():
                        raise
                    model_route = {
                        **model_route, "original": model, "alias": alternate,
                        "reasons": [*model_route["reasons"], "常规路由本地拦截，改由复杂路由核对"],
                    }
                    model = alternate
                    result = trace.call(measured, "selector", {**args, "model": model})
                rollout = None
                if not coordinate and not dialogue and not eval_prompt and result.get("choice") in options:
                    rollout, candidate = canary.compare(
                        database, scenario, release, args, result, trace.stages[-1]["ms"],
                        lambda payload: measured("selector", payload), routed=bool(model_route),
                    )
                    if candidate is not None:
                        model, version = candidate["target"]["model"], candidate["target"]["prompt"]
                        result = candidate["result"]
                choice = result.get("choice")
                if not isinstance(choice, str) or choice not in options:
                    raise ValueError("规划结果不在候选列表中")
                actual = result["usage"][-1]["model"] if result["usage"] else model
                selection = {"model": actual, "choice": choice}
                if coordinate:
                    selection["review"] = result.get("verdict")
                    if selection["review"] != "符合":
                        choice = "暂停"
                    version = "coordination-v1"
                if not dialogue:
                    selection.update(prompt=version, release=release["revision"])
                    if rollout:
                        selection["rollout"] = rollout
                if model != actual:
                    selection["alias"] = model
                usage += result["usage"]
            except (model_gateway.ModelError, route_guard.Blocked, WorkerUnavailable) as exc:
                if not coordinate:
                    raise
                routing["failure"] = type(exc).__name__
                choice = "暂停"
        if options[choice] is None:
            verdict = "hold"
            review["reason"] = "规划模型建议暂停，请核实执行意图"
            if coordinate:
                if routing.get("failure"):
                    review["reason"] = "规划模型不可用，请人工核实"
                routing.update(path="manual",level="low",reason=review["reason"])
        else:
            steps, _ = resolve(scenario, text, options[choice])
            audit = trace.call(
                dispatch,
                "auditor",
                {
                    "policy": data["policy"],
                    "text": text,
                    "scenario": scenario,
                    "grounded": use_grounding,
                    "coordinated_form": form,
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
    verification = None
    schedule = None
    if selection and verdict == "pass" and audit and audit["pass"]:
        verifier = collaboration_check.configured(selection["model"])
        selective = scheduling.selective()
        if selective:
            flags = scheduling.reasons(scenario, text, steps, dialogue)
            schedule = {"reasons": flags, "state": "required" if flags else "skipped"}
        if verifier and (not selective or flags):
            try:
                checked = trace.call(measured, "verifier", {
                    "model": verifier, "scenario": scenario, "text": text,
                    "source": data["evidence"]["source"]["text"],
                    "goal": data["policy"]["goal"], "actions": [k for k, _ in steps],
                })
            except (model_gateway.ModelError, route_guard.Blocked, WorkerUnavailable) as exc:
                if not selective:
                    raise
                if isinstance(exc, route_guard.Blocked):
                    state, label = "blocked", str(exc)
                    schedule["retry_after"] = exc.retry_after
                elif isinstance(exc, model_gateway.ModelTimeout):
                    state, label = "timeout", "响应超时"
                elif isinstance(exc, WorkerUnavailable):
                    state, label = "busy", "并发已满"
                else:
                    state, label = "error", "结果无法确认"
                schedule.update(state=state, stage="verifier")
                verdict = "hold"
                review["reason"] = "独立核对暂停 · " + label + "，请人工核实"
            else:
                usage += checked["usage"]
                verification = collaboration_check.outcome(checked, selection["model"])
                if schedule:
                    schedule["state"] = "verified" if verification["passed"] else "veto"
                if not verification["passed"]:
                    verdict = "hold"
                    review["reason"] = "独立模型核对未通过 · " + verification["decision"]
            if verdict == "hold" and (routing or selective):
                routing = {**(routing or {"revision":config63["revision"]}),
                           "path":"manual","level":"low","reason":review["reason"]}
    context = {
        **({"schedule": schedule} if schedule else {}),
        **({"verification": verification} if verification else {}),
        **({"phrase_revision": phrase_rev} if phrase_rev else {}),
        "_planning_calls": calls,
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
    if delivery:
        context["delivery"] = delivery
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
    if (ctx.get("intent") or {}).get("field") == "description":
        raise ValueError("请使用原因确认、修改或取消操作")
    correction = (ctx.get("intent") or {}).get("field") == "correction"
    if correction:
        if answer.strip() not in ("确认办理", "取消办理"):
            raise ValueError("请选择确认办理或取消办理")
        text = ctx["intent"]["candidate"] if answer.strip() == "确认办理" else "取消办理"
        key = f"intent-confirm:{job}"
    else:
        text = source["text"] + "\n补充：" + answer.strip()
        key = f"clarify:{job}:" + hashlib.sha256(text.encode()).hexdigest()
    with database() as db:
        prior = db.execute(
            "SELECT job FROM receipts WHERE request=?", (key,)
        ).fetchone()
    if prior:
        result = inspect_job(prior[0])
    else:
        result = inspect_job(
            propose(
                source["scenario"], text, thread=ctx["thread"], auto_plan=True,
                parent=job, dialogue={
                    "question": ctx["question"], "original": source["text"],
                    "answer": answer.strip(),
                }, request_id=key,
            )
        )
    if correction and (result["text"] != text or result["context"]["parent"] != job):
        raise ValueError("该申请已有不同决定，请查看关联单")
    return result


def review(job, approved, revision=None, checkpoint=None):
    with database() as db:
        decide(db, job, approved, revision, checkpoint)
    return inspect_job(job)
