"""Compile reviewed JSON additions into the existing business configuration files."""

import argparse
import json
import re
from pathlib import Path

ROOT = Path(__file__).parent / "business"
PROFILES = json.loads((ROOT / "industries.json").read_text())


def compile_profiles(profiles):
    names = [
        "scenarios",
        "knowledge",
        "approvals",
        "planning",
        "routes",
        "intake",
        "delivery",
        "strategy",
        "triage",
    ]
    cfg = {n: json.loads((ROOT / (n + ".json")).read_text()) for n in names}
    for key, p in profiles.items():
        if key in cfg["scenarios"] and not cfg["scenarios"][key].get("form_required"):
            raise ValueError("不能覆盖已有业务")
        main = p["tool"]
        extra, label, append = p["extra"]
        if (
            {main, extra} != {"ticket", "note"}
            or type(p["approvals"]) is not int
            or p["approvals"] not in (1, 2)
        ):
            raise ValueError("仅支持登记与工单，审批人数应为 1 或 2")
        if not p["patterns"] or not all(
            re.search(pattern, p["request"]) for pattern in p["patterns"]
        ):
            raise ValueError("示例与必填字段不符")
        cfg["scenarios"][key] = {
            "title": p["title"],
            "tool": main,
            "goal": p["goal"],
            "example": p["request"],
            "required": p["forms"],
            "intent_any": p["verbs"],
            "form_required": True,
            "append_sentence": append.rstrip("。"),
            "hold_if": p["hold_if"],
            "evaluation": [
                [p["request"], [main]],
                [p["second"], [main]],
                [p["request"] + append, [main, extra]],
                *[[p[k], []] for k in ("stop", "question", "missing", "blocked")],
            ],
            "patterns": p["patterns"],
            "hint": p["hint"],
            "named": p["approvals"] > 1,
        }
        if "field_hints" in p:
            hints = p["field_hints"]
            if (
                not isinstance(hints, list)
                or len(hints) != len(p["patterns"])
                or not all(isinstance(h, str) and h.strip() for h in hints)
            ):
                raise ValueError("字段提示必须与必填项逐项对应")
            cfg["scenarios"][key]["field_hints"] = hints
        if "description_scope" in p:
            scope = p["description_scope"]
            if (
                not scope["label"]
                or not scope["pause_outside"]
                or re.fullmatch(scope["values"], "")
            ):
                raise ValueError("描述字段和暂停条件不能为空")
            if scope.get("clarify") and (
                re.fullmatch(scope["clarify"], "")
                or "{value}" not in scope.get("question", "")
            ):
                raise ValueError("请配置明确的追问范围与问题")
            cfg["scenarios"][key]["description_scope"] = scope
        cfg["knowledge"][key] = [[p["source"][0], p["forms"], p["source"][1]]]
        cfg["approvals"]["scenarios"][key] = p["approvals"]
        cfg["planning"][key] = {extra: label}
        cfg["routes"]["optional"][key] = [extra]
        cfg["intake"]["signals"][key] = p["forms"]
        cfg["intake"]["requests"][key] = p["verbs"]
        cfg["intake"]["clarify"][key] = p["hint"]
        cfg["delivery"][key] = {
            **{k: p[k] for k in ("title", "industry", "owner", "request", "stop")},
            "extras": {extra: append},
        }
        cfg["strategy"]["probes"][key] = [
            p["request"],
            p["request"] + append,
            p["question"],
            p["stop"],
            p["request"] + "涉及导出个人信息",
        ]
        cfg["triage"]["direct"][key] = p["verbs"]
    stale = {
        key for key, v in cfg["scenarios"].items() if v.get("form_required")
    } - profiles.keys()
    if stale:
        raise ValueError("业务模板已移除，需先迁移旧场景并清理配置")
    return cfg


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    for key, data in compile_profiles(PROFILES).items():
        path = ROOT / (key + ".json")
        if json.loads(path.read_text()) != data:
            if args.check:
                raise SystemExit(f"配置未同步 {path.name}")
            path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n")
