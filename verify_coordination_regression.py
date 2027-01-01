"""Measure unintended changes to V11.0 on the original 64 cases."""

import json
import os
from unittest.mock import patch

import model_checks
import model_gateway
from benchmark_routing import ROUTES
from verify_intent11 import ROOT, SUITES
from verify_reliability import isolated, require, server


def run():
    model = ROUTES["a"][0]["model"]
    versions = model_checks.identities([model])
    with patch.dict(os.environ, INFERENCE_TIMEOUT_SECONDS="90"):
        model_gateway.generate(model, "预热，请选择暂停", ["暂停", "仅主动作"], [])
    rows = []
    with (
        isolated() as members,
        patch.dict(
            os.environ,
            AGENT_COORDINATION="1",
            AGENT_EVIDENCE_FIRST="0",
            AGENT_RULES_FIRST="0",
            AGENT_CONFIRM_INTENT="0",
            AGENT_VERIFIER="",
            AGENT_PLANNERS='{"default":"a"}',
            MODEL_ROUTES=json.dumps(ROUTES),
        ),
        server(members) as (call, _),
    ):
        for suite, file in SUITES.items():
            for i, (scene, text, expected) in enumerate(
                json.loads((ROOT / file).read_text()), 1
            ):
                j = call(
                    "POST",
                    "/jobs",
                    body={"scenario": scene, "text": text, "auto_plan": True},
                    status=201,
                )
                require(not j["attempts"], "unexpected execution")
                actual = (
                    [k for k, _ in j["steps"]] if j["status"] == "pending" else None
                )
                c = j["context"]
                rows.append(
                    {
                        "suite": suite,
                        "case": i,
                        "path": c["routing"]["path"],
                        "called": bool(c["usage"]),
                        "actual": actual,
                        "correct": actual == expected,
                    }
                )
    require(model_checks.identities([model]) == versions, "model changed")
    return {"versions": versions, "rows": rows}


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
