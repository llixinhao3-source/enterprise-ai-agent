"""Opt-in model review scheduling. Failures never authorize execution."""

import os

import governance
import model_policy
import strategy


def selective():
    mode = os.getenv("AGENT_VERIFIER_MODE", "all")
    if mode not in ("all", "selective"):
        raise ValueError("AGENT_VERIFIER_MODE 仅支持 all 或 selective")
    if mode == "selective" and not os.getenv("AGENT_VERIFIER", "").strip():
        raise ValueError("按需核对必须配置 AGENT_VERIFIER")
    return mode == "selective"


def reasons(scene, text, steps, dialogue):
    rules = model_policy.RULES["defaults"] | model_policy.RULES["scenarios"].get(
        scene, {}
    )
    flags = {
        "多步骤": len(steps) > 1,
        "多人审批": governance.POLICY["scenarios"].get(
            scene, governance.POLICY["default"]
        )
        > 1,
        "补充对话": bool(dialogue),
        "敏感请求": bool(strategy.risk(text)),
        "长请求": len(text.strip()) >= rules["min_chars"],
        "场景关注词": any(t in text for t in rules.get("terms", [])),
    }
    return [name for name, active in flags.items() if active]


def seconds():
    raw = os.getenv("VERIFIER_TIMEOUT_SECONDS", "12")
    if (
        not raw.isascii()
        or not raw.isdigit()
        or len(raw) > 2
        or not 1 <= int(raw) <= 90
    ):
        raise ValueError("核对超时须为 1 至 90 秒")
    import route_guard

    return min(int(raw), route_guard.policy()["timeout_seconds"])
