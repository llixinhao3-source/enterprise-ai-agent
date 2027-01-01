"""Extract business intent and audit a proposed action list without another LLM."""

import json
import re
from pathlib import Path

import planning
import workflows

RULES = json.loads((Path(__file__).parent / "business/intent.json").read_text())


INTAKE = json.loads((Path(__file__).parent / "business/intake.json").read_text())


def without_forms(text, forms):
    for label in sorted(forms, key=len, reverse=True):
        text = text.replace(label, " ")
    return text


def description_span(text, scope):
    """Only a delimited, fully recognized field value may explain a negation."""
    label = re.escape(scope["label"])
    field = re.search(
        rf"(?:^|[，,。；;\n])\s*{label}\s*[:：]?\s*([^，,。；;\n]+)", text
    )
    if field and re.fullmatch(scope["values"], field[1].strip()):
        return field.span(1)
    return None


def acknowledged(policy, value):
    # Never persist or modify the shared rules. Accept only the exact scoped value.
    scope = policy["description_scope"]
    if not re.fullmatch(scope["clarify"], value):
        raise ValueError("请重新预览原因")
    return {**policy, "description_scope": {**scope, "values": re.escape(value)}}


def interpret(scenario, policy, text):
    span = None

    def has(terms):
        return any(t in text for t in terms)

    # Only standalone clauses cancel. Substrings can describe items or payment status.
    clauses = re.split(r"[，,。；;！？!?、…\n]+", text)
    if any(part.strip() in INTAKE["withdrawals"] for part in clauses):
        return {"intent": "pause", "extras": []}

    if policy.get("form_required"):
        rest = without_forms(text, policy["required"])
        blocked = (
            RULES["pause"]
            + INTAKE["unsupported"]
            + INTAKE["pause"]
            + policy.get("hold_if", [])
        )
        if planning.consultation(text) or any(w in rest for w in blocked):
            return {"intent": "pause", "extras": []}
        counts = [len(re.findall(pattern, text)) for pattern in policy["patterns"]]
        if (
            not has(policy["required"])
            or not has(policy["intent_any"])
            or any(n != 1 for n in counts)
        ):
            question = policy["hint"]
            hints = policy.get("field_hints", [])
            if (
                len(hints) == len(counts)
                and has(policy["intent_any"])
                and max(counts, default=0) == 1
            ):
                missing = [hint for hint, n in zip(hints, counts) if not n]
                if missing:
                    question = "请补充" + "、".join(missing) + "。"
            return {"intent": "ask", "field": "missing", "question": question}
        if scope := policy.get("description_scope"):
            span = description_span(text, scope)
            if not span and scope.get("clarify"):
                candidate = description_span(
                    text, {**scope, "values": scope["clarify"]}
                )
                if candidate:
                    value = text[slice(*candidate)].strip()
                    checked = interpret(scenario, acknowledged(policy, value), text)
                    if checked["intent"] != "request":
                        return checked
                    return {
                        "intent": "ask",
                        "field": "description",
                        "value": value,
                        "extras": checked["extras"],
                        "question": scope["question"].replace("{value}", value),
                    }
            outside = text if not span else text[: span[0]] + " " + text[span[1] :]
            if any(word in outside for word in scope["pause_outside"]):
                return {"intent": "pause", "extras": []}
    fields = RULES["fields"].get(scenario)
    if (
        planning.consultation(text)
        or (not policy.get("form_required") and has(RULES["pause"]))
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
    result = {"intent": "request", "extras": extras}
    if span:
        result["description_span"] = list(span)
    return result


def audit(data):
    scenario, text = data["scenario"], data["text"]
    proposed = data["actions"]
    policy = data["policy"]
    if data.get("coordinated_form"):
        expected = coordinated_form(scenario, policy, text)
    else:
        expected = (grounded if data.get("grounded") else interpret)(
            scenario, policy, text
        )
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


EVIDENCE = json.loads(
    (Path(__file__).parent / "business/intent_evidence.json").read_text()
)


def grounded_policy(scene, policy):
    aliases = EVIDENCE["aliases"].get(scene, [])
    if not aliases:
        return policy
    return {**policy, "intent_any": policy.get("intent_any", []) + aliases}


def grounded(scene, policy, text):
    """Only positively evidenced actions can enter the optional rules path."""
    intent = interpret(scene, policy, text)
    if (
        intent["intent"] == "pause"
        or re.search(EVIDENCE["stop"], text)
        or any(w in text for w in INTAKE["unsupported"])
    ):
        return {"intent": "pause", "extras": []}
    if intent["intent"] == "ask":
        return intent

    def ask(field):
        return {
            "intent": "ask",
            "field": field,
            "question": EVIDENCE["ask_" + field],
            "extras": [],
        }

    extras, evidence, denied = [], {}, {}
    remaining = text
    for key in workflows.RULES["optional"].get(scene, []):
        rule = EVIDENCE["extras"][key]
        veto = re.search(rule["deny"], text)
        remaining = re.sub(rule["deny"], " ", remaining)
        positive = re.search(rule["allow"], remaining)
        if veto:
            denied[key] = veto[0]
        if positive:
            if veto or not planning.supported(text, [key]):
                return ask("extra")
            evidence[key] = positive[0]
            extras.append(key)
        elif re.search(rule["target"], remaining):
            return ask("extra")
    main = re.search(EVIDENCE["main"][scene], remaining)
    if (
        not main
        or not re.search(EVIDENCE["request"], remaining)
        or re.search(EVIDENCE["unclear"], remaining)
    ):
        return ask("main")
    return {
        "intent": "request",
        "extras": extras,
        "main_evidence": main[0],
        "extra_evidence": evidence,
        "excluded": denied,
    }


COORDINATION = json.loads(
    (Path(__file__).parent / "business/coordination.json").read_text()
)


def coordinated_form(scene, policy, text):
    """Keep form validation and scoped descriptions ahead of optional steps."""
    intent = interpret(scene, policy, text)
    if intent["intent"] != "request":
        return intent
    rest = without_forms(text, policy["required"])
    if re.search(EVIDENCE["stop"], rest):
        return {"intent": "pause", "extras": []}
    span = intent.get("description_span")
    outside = text if not span else text[: span[0]] + " " + text[span[1] :]
    evidence = {}
    for key in workflows.RULES["optional"].get(scene, []):
        rule = EVIDENCE["extras"][key]
        if not re.search(rule["target"], text) and key not in intent["extras"]:
            continue
        match = re.search(COORDINATION["form_extra"][key], outside)
        if (
            not match
            or key not in intent["extras"]
            or re.search(rule["deny"], outside)
            or re.search(EVIDENCE["unclear"], outside)
        ):
            return {
                "intent": "ask",
                "field": "extra",
                "extras": [],
                "question": EVIDENCE["ask_extra"],
            }
        evidence[key] = match[0]
    if re.search(EVIDENCE["unclear"], outside):
        return {
            "intent": "ask",
            "field": "main",
            "extras": [],
            "question": EVIDENCE["ask_main"],
        }
    return {**intent, "extra_evidence": evidence}


def complexity(text, intent):
    rule = COORDINATION["model"]
    if len(intent["extras"]) >= rule["min_extras"]:
        return "多个附加动作"
    if len(text.strip()) >= rule["min_chars"]:
        return "长请求"
    return next((word for word in rule["terms"] if word in text), None)
