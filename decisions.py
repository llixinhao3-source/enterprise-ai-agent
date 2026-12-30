"""Extract business intent and audit a proposed action list without another LLM."""

import json
from pathlib import Path

import planning
import workflows

RULES = json.loads((Path(__file__).parent / "business/intent.json").read_text())


def interpret(scenario, policy, text):
    def has(terms):
        return any(t in text for t in terms)

    fields = RULES["fields"].get(scenario)
    if (
        planning.consultation(text)
        or has(RULES["pause"])
        or has(policy.get("hold_if", []))
    ):
        return {"intent": "pause", "extras": []}
    if fields:
        if not has(policy["required"]):
            if not has(fields["signals"]):
                return {"intent": "pause", "extras": []}
            return {
                "intent": "ask",
                "field": "missing",
                "question": fields["missing"],
                "extras": [],
            }
        intent = fields.get("intent", policy.get("intent_any"))
        if intent and not has(intent):
            return {
                "intent": "ask",
                "field": "unclear",
                "question": fields["unclear"],
                "extras": [],
            }
    extras = []
    for name in workflows.RULES["optional"].get(scenario, []):
        if has(RULES["extras"].get(name, [])) and planning.supported(text, [name]):
            extras.append(name)
    return {"intent": "request", "extras": extras}


def audit(data):
    scenario, text = data["scenario"], data["text"]
    proposed = data["actions"]
    policy = data["policy"]
    expected = interpret(scenario, policy, text)
    if expected["intent"] != "request" or not proposed or proposed[0] != policy["tool"]:
        return {"pass": False, "reason": "主动作与请求不符"}
    if not planning.supported(text, proposed[1:]):
        return {"pass": False, "reason": "附加动作缺少依据或与原话冲突"}
    missing = [name for name in expected["extras"] if name not in proposed[1:]]
    if missing:
        labels = [planning.LABELS[scenario][name] for name in missing]
        return {"pass": False, "reason": "建议计划可能漏办，请核对" + "、".join(labels)}
    if proposed[1:] != expected["extras"]:
        return {"pass": False, "reason": "附加步骤或顺序与业务规则不一致"}
    return {"pass": True, "reason": "主动作和附加步骤已核对"}
