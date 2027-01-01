"""Read-only, department-local projection for the named administrator."""

import json
import time
import uuid
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path

import connector_gateway
import workspace

RULES = json.loads(
    Path(__file__).with_name("business").joinpath("diagnostics.json").read_text()
)
EVENTS = {
    "submitted": "已提交",
    "rejected": "审批驳回",
    "studio_withdraw": "已撤回",
    "tool_denied": "工具未获授权",
    "connector_queued": "等待投递",
    "connector_denied": "未获投递许可",
    "dispatch_added": "已入队",
    "dispatch_resumed": "复核后入队",
    "dispatch_claim": "已领取",
    "dispatch_promoted": "已加急",
    "dispatch_expired": "领取超时",
    "retry": "重试工具",
}
OUTCOME = {
    "done": "成功",
    "failed": "失败",
    "retry": "失败，可重试",
    "blocked": "业务冲突",
    "rolled_back": "已回滚",
}


def epoch(at):
    return int(datetime.fromisoformat(at).replace(tzinfo=UTC).timestamp())


def meter(rows, enabled):
    def total(key):
        values = [r.get(key) for r in rows]
        return sum(values) if values and None not in values else None

    costs = [r.get("estimated_cny") for r in rows]
    return {
        "enabled": bool(enabled),
        "input": total("input"),
        "output": total("output"),
        "cny": format(sum(Decimal(str(v)) for v in costs), "f")
        if costs and None not in costs
        else None,
    }


def classify(status, delivery, wait, stamp, online):
    if status == "failed":
        return "failed"
    if (
        status == "pending"
        and wait is not None
        and wait >= RULES["approval_warning_seconds"]
    ):
        return "overdue"
    if not delivery:
        return None
    state = delivery["state"]
    task = delivery.get("schedule") or {}
    phase = task.get("phase")
    if phase in ("dead", "paused"):
        return phase
    if state == "blocked":
        return "blocked"
    if state == "failed":
        return "exhausted"
    if phase in ("waiting", "running"):
        if not online:
            return "offline"
        if phase == "running" and task["due"] <= stamp:
            return "expired"
        if phase == "waiting" and state == "retry":
            return "retry"
    elif state == "retry":
        return "manual"
    return None


def project(db, job, status, ctx, delivery, online):
    stamp = int(time.time())
    trace = ctx.get("observation", {})
    spec = ctx["studio"]
    ident = (
        trace.get("id")
        or uuid.uuid5(uuid.NAMESPACE_URL, f"studio/{workspace.scope.get()}/{job}").hex
    )
    timeline = []

    def add(label, at=None, ms=None):
        timeline.append({"label": label, "at": at, "ms": ms})

    if spec.get("model"):
        add("模型预审通过", ms=trace.get("ms"))
    start = end = None
    denied = False
    for at, action, raw in db.execute(
        "SELECT at,action,detail FROM audit WHERE job=? ORDER BY seq", (job,)
    ):
        item = json.loads(raw)
        if action == "tool_denied":
            denied = True
        if action == "submitted":
            start = epoch(at)
        if action in ("rejected", "studio_withdraw"):
            end = epoch(at)
        if action == "approved":
            add(f"审批通过 {item['count']}/{item['required']}", at)
            if item["count"] >= item["required"]:
                end = epoch(at)
        elif action == "executed":
            for tool, outcome, ms in db.execute(
                "SELECT tool,outcome,ms FROM tool_trace WHERE job=? AND attempt=? ORDER BY ordinal",
                (job, item["attempt"]),
            ):
                title = RULES["tools"].get(tool, tool)
                add(f"{title} · {OUTCOME.get(outcome, outcome)}", at, ms)
        elif action == "connector_attempt":
            name = connector_gateway.CATALOG.get(item["name"], {}).get(
                "title", item["name"]
            )
            reason = (
                "超时"
                if item.get("detail") == "模拟超时"
                or "Timeout" in item.get("detail", "")
                else OUTCOME.get(item["state"], "失败")
            )
            add(
                f"{name} 第 {item['attempt']} 次投递 · {reason}",
                at,
                item.get("ms"),
            )
        elif action == "dispatch_result" and item.get("delay"):
            add(f"退避 {item['delay']} 秒", at)
        elif action in EVENTS:
            add(EVENTS[action], at)
    wait = (
        max(0, (end if end is not None else stamp) - start)
        if start is not None and (end is not None or status == "pending")
        else None
    )
    code = classify(status, delivery, wait, stamp, online)
    if denied and status == "pending":
        code = "denied"
    fallback = {
        "done": "已完成",
        "pending": "等待审批",
        "rejected": "已驳回",
        "withdrawn": "已撤回",
    }.get(status, "待核对")
    if delivery and delivery["state"] != "done":
        fallback = {"running": "投递中", "waiting": "排队中"}.get(
            (delivery.get("schedule") or {}).get("phase"), "等待手动投递"
        )
    title, hint = RULES["alerts"].get(code, (fallback, ""))
    return {
        "job": job,
        "title": spec["title"],
        "id": ident,
        "calls": trace.get("calls", []),
        "wait": wait,
        "alert": code,
        "state": title,
        "hint": hint,
        "usage": meter(ctx.get("usage", []), spec.get("model")),
        "timeline": timeline,
    }
