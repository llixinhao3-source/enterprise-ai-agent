"""Probe candidate coverage independently of the original confirmation templates."""

import json
import os

from benchmark_routing import ROUTES
from verify_confirmation import ROOT, replay
from verify_reliability import isolated, server


def run():
    items = json.loads((ROOT / "paraphrases.json").read_text())
    with isolated() as members:
        os.environ.update(
            AGENT_PLANNERS='{"default":"a"}',
            MODEL_ROUTES=json.dumps(ROUTES),
            AGENT_RULES_FIRST="1",
            AGENT_CONFIRM_INTENT="1",
            AGENT_SEMANTIC_HINT="1",
            AGENT_VERIFIER="",
            AGENT_VERIFIER_MODE="all",
            INFERENCE_TIMEOUT_SECONDS="60",
        )
        with server(members, timeout=100) as (call, _):
            return [
                replay(call, scene, text, "confirm", expected)
                for scene, text, expected in items
            ]


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
