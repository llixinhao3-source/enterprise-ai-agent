import json
import os
import subprocess
import sys
from contextlib import closing
from pathlib import Path

import budget
import governance
import planning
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
    except (subprocess.SubprocessError, OSError, json.JSONDecodeError) as exc:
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
    return json.loads(result.stdout)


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
    entry = None
    if active:
        with database() as db:
            entry = budget.reserve_stage(db, role)
    result = dispatch(role, data)
    result["usage"] = price(result["usage"])
    if entry is not None:
        with database() as db:
            budget.settle(db, entry, result["usage"])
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
):
    if auto_plan:
        planning.check(scenario, extra, branch, revision)
    with database() as db:
        if revision is not None:
            if extra or branch:
                raise ValueError("版本任务不可覆盖步骤")
            config = workspace.get(db, scenario, revision)
            extra, branch = config["extra"], config["branch"]
        memory = workspace.recent(db, scenario, thread)
    steps, route = resolve(scenario, text, extra, branch)
    data = {"policy": SCENARIOS[scenario], "text": text, "scenario": scenario}
    data["memory"] = memory
    data["evidence"] = metered("retriever", data)
    data["plan"] = dispatch("planner", data)
    review = metered("reviewer", data)
    verdict = review["verdict"]
    selection = None
    usage = data["evidence"]["usage"] + review["usage"]
    if auto_plan and verdict == "pass" and planning.consultation(text):
        review["reason"] = "请求可能是咨询或暂缓办理，暂停规划"
        verdict = "hold"
    if auto_plan and verdict == "pass":
        model = planning.route(scenario)
        options = planning.choices(scenario)
        result = metered(
            "selector",
            {
                "model": model,
                "text": text,
                "scenario": scenario,
                "goal": data["policy"]["goal"],
                "source": data["evidence"]["source"]["text"],
            },
        )
        choice = result.get("choice")
        if not isinstance(choice, str) or choice not in options:
            raise ValueError("规划结果不在候选列表中")
        selection = {"model": model, "choice": choice}
        usage += result["usage"]
        if options[choice] is None:
            verdict = "hold"
            review["reason"] = "规划模型建议暂停，请核实执行意图"
        elif not planning.supported(text, options[choice]):
            verdict = "hold"
            review["reason"] = "附加动作缺少明确依据或与请求冲突，请人工确认"
        else:
            steps, _ = resolve(scenario, text, options[choice])
    context = {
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
    }
    action = data["plan"]["tool"]
    if action not in TOOLS or action != data["policy"]["tool"]:
        raise ValueError("动作不匹配")
    with database() as db:
        return record(db, text, action, verdict, (scenario, steps), context, request_id)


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
        return dict(
            id=job,
            approval=governance.snapshot(db, job),
            text=row[0],
            action=row[1],
            status=row[2],
            result=row[3],
            events=[list(event) for event in log],
            **workflows.history(db, job),
        )


def review(job, approved):
    with database() as db:
        decide(db, job, approved)
    return inspect_job(job)
