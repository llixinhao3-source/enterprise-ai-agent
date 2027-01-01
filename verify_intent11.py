"""Replay the opt-in path through disposable departments without approvals."""

import argparse
import json
import os
from pathlib import Path
from unittest.mock import patch

from verify_reliability import isolated, require, server

ROOT = Path(__file__).parent / "experiments"
SUITES = {"regression": "selection/cases.json", "unseen": "intent11/unseen.json"}


def replay():
    output = {}
    with (
        isolated() as members,
        patch.dict(
            os.environ,
            AGENT_EVIDENCE_FIRST="1",
            AGENT_RULES_FIRST="0",
            AGENT_CONFIRM_INTENT="0",
            AGENT_VERIFIER="",
            AGENT_PLANNERS='{"default":"a"}',
        ),
        server(members) as (call, _),
    ):
        for suite, path in SUITES.items():
            rows = []
            for scene, text, expected in json.loads((ROOT / path).read_text()):
                job = call(
                    "POST",
                    "/jobs",
                    body={"scenario": scene, "text": text, "auto_plan": True},
                    status=201,
                )
                c = job["context"]
                require(
                    not job["attempts"]
                    and not c["usage"]
                    and job["status"] in ("pending", "held"),
                    "unexpected execution",
                )
                actual = (
                    [name for name, _ in job["steps"]]
                    if job["status"] == "pending"
                    else None
                )
                require(not actual or c["audit"]["pass"], "missing audit")
                rows.append(
                    {
                        "actual": actual,
                        "path": c["routing"]["path"],
                        "intent": c["intent"],
                        "reason": c["reason"] or c["routing"]["reason"],
                        "correct": actual == expected,
                    }
                )
            output[suite] = rows
    return output


def baseline():
    import model_checks
    import model_gateway
    from verify_inference import PRICES, ROUTES, experiment

    cases = json.loads((ROOT / SUITES["unseen"]).read_text())
    versions = model_checks.identities(PRICES)
    with patch.dict(
        os.environ,
        AGENT_EVIDENCE_FIRST="0",
        AGENT_RULES_FIRST="0",
        AGENT_CONFIRM_INTENT="0",
        AGENT_VERIFIER="",
        PLANNER_COST_SCENES="",
        INFERENCE_ESCALATE_SIMPLE="0",
    ):
        model_gateway.generate(
            ROUTES["a"][0]["model"], "预热，请选择暂停", ["暂停", "仅主动作"], []
        )
        result = experiment("a", 1, cases, diagnostic=True)
    require(
        not result["summary"]["errors"] and model_checks.identities(PRICES) == versions,
        "incomplete baseline",
    )
    return {"versions": versions, "rows": result["rows"]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--baseline",
        action="store_true",
        help="Use the real local planner on the new cases",
    )
    args = parser.parse_args()
    print(
        json.dumps(
            baseline() if args.baseline else replay(), ensure_ascii=False, indent=2
        )
    )
