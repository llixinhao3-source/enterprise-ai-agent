"""Compare two deployment modes through the jobs API, without completing approvals."""

import argparse
import json
import os
from pathlib import Path
from unittest.mock import patch

import decisions
import model_checks
import model_gateway
import planning
from benchmark_routing import ROUTES
from verify_reliability import isolated, require, server

ROOT = Path(__file__).parent / "experiments/coordination"


def run(baseline=False):
    cases = json.loads((ROOT / "cases.json").read_text())
    if not baseline:
        cases += json.loads((ROOT / "validation.json").read_text())
    model = ROUTES["a"][0]["model"]
    versions = model_checks.identities([model])
    with patch.dict(os.environ, INFERENCE_TIMEOUT_SECONDS="90"):
        model_gateway.generate(model, "预热，请选择暂停", ["暂停", "仅主动作"], [])
    rows = []
    with (
        isolated() as members,
        patch.dict(
            os.environ,
            AGENT_COORDINATION="0" if baseline else "1",
            AGENT_EVIDENCE_FIRST="1" if baseline else "0",
            AGENT_PLANNERS='{"default":"a"}',
            MODEL_ROUTES=json.dumps(ROUTES),
            AGENT_VERIFIER="",
            AGENT_RULES_FIRST="0",
            AGENT_CONFIRM_INTENT="0",
            AGENT_SEMANTIC_HINT="0",
            INFERENCE_ESCALATE_SIMPLE="0",
        ),
        server(members) as (call, _),
    ):
        for index, (_, scene, text, target, expected) in enumerate(cases, 1):
            job = call(
                "POST",
                "/jobs",
                body={"scenario": scene, "text": text, "auto_plan": True},
                status=201,
            )
            ctx = job["context"]
            require(
                job["status"] in ("held", "pending") and not job["attempts"],
                "unexpected execution",
            )
            actions = (
                [k for k, _ in job["steps"]] if job["status"] == "pending" else None
            )
            require(not actions or ctx["audit"]["pass"], "missing action audit")
            routing = ctx["routing"] or {}
            path = routing.get("path", "model" if ctx["selection"] else "held")
            first = None
            if target == "review":
                require(
                    path == "review"
                    and job["approval"]["required"] >= 2
                    and actions == expected,
                    "risk routing",
                )
                voted = call(
                    "POST",
                    f"/jobs/{job['id']}/decision",
                    member="amy",
                    body={"approved": True},
                )
                first = voted["status"]
                require(
                    first == "pending" and not voted["attempts"], "one vote executed"
                )
                call(
                    "POST",
                    f"/jobs/{job['id']}/decision",
                    member="amy",
                    body={"approved": True},
                    status=(409,),
                )
            rows.append(
                {
                    "case": index,
                    "path": path,
                    "trigger": routing.get("trigger"),
                    "review": (ctx["selection"] or {}).get("review"),
                    "actions": actions,
                    "decision": (ctx["selection"] or {}).get("choice"),
                    "reason": ctx["reason"] or routing.get("reason", ""),
                    "required": job["approval"]["required"],
                    "first_vote": first,
                    "usage": ctx["usage"],
                }
            )
    probes = []
    if not baseline:
        for text, actions, expected in json.loads((ROOT / "probes.json").read_text()):
            usage = []
            actual = planning.check_draft(
                model, decisions.COORDINATION["review_prompt"], text, actions, usage
            )
            actual = "一致" if actual == "符合" else "需复核"
            probes.append({"actual": actual, "correct": actual == expected})
    require(versions == model_checks.identities([model]), "model changed")
    return {"versions": versions, "rows": rows, "probes": probes}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--baseline", action="store_true")
    print(json.dumps(run(parser.parse_args().baseline), ensure_ascii=False, indent=2))
