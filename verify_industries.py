"""Compare two local planners on registered application forms, without votes."""

import json
import os
from unittest.mock import patch

import model_checks
from build_industries import PROFILES
from service import SCENARIOS
from verify_inference import PRICES, experiment
from verify_reliability import require


def run():
    cases = [[k, t, a or None] for k in PROFILES for t, a in SCENARIOS[k]["evaluation"]]
    versions = model_checks.identities(PRICES)
    runs = {}
    with patch.dict(os.environ, INFERENCE_ESCALATE_SIMPLE="0"):
        for name in ("model", "hybrid"):
            runs[name] = experiment(
                "adaptive", 2, cases, diagnostic=True, hybrid=name == "hybrid"
            )
    require(model_checks.identities(PRICES) == versions, "model changed")
    return {
        "models": {k: v.removeprefix("sha256:")[:12] for k, v in versions.items()},
        "prices": PRICES,
        "cases": cases,
        "runs": runs,
    }


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
