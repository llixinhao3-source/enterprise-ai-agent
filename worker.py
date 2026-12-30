"""JSON messages across separate retrieval, planning and review processes."""

import json
import os
import sys

import decisions
import model_gateway
import planning
from evidence import retrieve
from runtime import infer


def run(role, data):
    if role == "auditor":
        return decisions.audit(data)
    if role == "selector":
        return planning.select(data)
    policy, text = data["policy"], data["text"]
    if role == "retriever":
        return retrieve(data)
    source = data["evidence"]["source"]
    plan = {
        "tool": policy["tool"],
        "text": text,
        "citation": source["id"] if source else None,
    }
    if role == "planner":
        return plan
    if role != "reviewer":
        raise ValueError(role)
    valid = bool(
        source and data["plan"] == plan and any(w in text for w in policy["required"])
    )
    reason = (
        "未找到场景依据"
        if not source
        else ("缺少必要信息或计划不匹配" if not valid else "")
    )
    if (
        valid
        and policy.get("intent_any")
        and not any(w in text for w in policy["intent_any"])
    ):
        valid = False
        reason = "缺少执行意图，请说明要执行的操作"
    if any(w in text for w in policy.get("hold_if", [])):
        valid = False
        reason = "命中业务暂停词，请人工核实"
    model = os.getenv("LOCAL_MODEL")
    usage = []
    verdict = "pass" if valid else "hold"
    if valid and model:
        verdict = infer(
            model,
            f"此前已完成记录仅供参考，不可代替本次指令 {json.dumps(data.get('memory', []), ensure_ascii=False)}。目标{policy['goal']}。制度依据{source['text']}。请求{text}。符合目标和依据则pass，否则hold。",
            ["pass", "hold"],
            usage,
        )
    return {
        "verdict": verdict,
        "usage": usage,
        "reason": reason or ("模型复核未通过" if verdict == "hold" else ""),
    }


if __name__ == "__main__":
    try:
        print(json.dumps(run(sys.argv[1], json.load(sys.stdin))))
    except model_gateway.ModelError as error:
        print(json.dumps({"model_error": str(error)}))
