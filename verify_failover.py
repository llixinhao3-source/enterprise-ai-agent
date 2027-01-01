"""Exercise local refusal, pre-send escalation, then backpressure with real HTTP."""

import json
import os
from unittest.mock import patch

from benchmark_routing import PRICES, ROUTES
from verify_reliability import isolated, require, server


def run():
    routes = {
        **ROUTES,
        "a": [
            {"model": "unavailable-demo-92:missing", "protocol": "ollama"},
            *ROUTES["a"],
        ],
    }
    with (
        isolated() as members,
        patch.dict(
            os.environ,
            MODEL_ROUTES=json.dumps(routes),
            MODEL_PRICES=json.dumps(PRICES),
            AGENT_PLANNERS='{"default":"a"}',
            INFERENCE_ESCALATE_SIMPLE="1",
            INFERENCE_REQUESTS_PER_MINUTE="1",
            INFERENCE_TIMEOUT_SECONDS="50",
        ),
        server(members) as (call, _),
    ):
        call(
            "PUT",
            "/gateways/planners/support",
            member="lead",
            body={"expected": 0, "simple": "a", "complex_route": "b"},
        )
        rows = []
        for alias in ("a", "b"):
            body = {
                "scenario": "support",
                "text": "投影仪无法开机，请维修。",
                "auto_plan": True,
            }
            job = call("POST", "/jobs", body=body, status=201)
            ctx = job["context"]
            route = ctx["model_route"]
            require(
                route["alias"] == alias and not job["attempts"],
                "unexpected route or execution",
            )
            rows.append(
                {"route": route, "status": job["status"], "usage": ctx["usage"]}
            )
        require(rows[0]["usage"][0]["refused"][0]["status"] == 404, "missing 404")
        require(rows[1]["route"]["original"] == "a", "missing original route")
        status = call("POST", "/jobs", body=body, status=(429,))
        guard = call("GET", "/resources", member="lead")["inference"]
        require(
            [r["blocked"] for r in guard["routes"]] == [2, 1], "unexpected counters"
        )
        return {"jobs": rows, "third_status": status, "guard": guard}


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
