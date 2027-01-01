"""Measure planning decisions only. No approval, execution, or employee data."""

import json
import os
from unittest.mock import patch

import model_checks
from improvement import FIXED
from routed_eval import CASES
from verify_inference import PRICES, experiment
from verify_reliability import require

SAMPLES = [[s, t, a or None] for s, t, _, a in FIXED] + CASES


def run():
    versions = model_checks.identities(PRICES)
    results = {}
    with patch.dict(os.environ, INFERENCE_ESCALATE_SIMPLE="0"):
        for k in ("model", "hybrid"):
            result = experiment(
                "adaptive", 2, SAMPLES, diagnostic=True, hybrid=k == "hybrid"
            )
            for row in result["rows"]:
                if row.get("usage"):
                    require(row["prompt"] == "v1", "unexpected version")
            results[k] = result
    require(versions == model_checks.identities(PRICES), "models changed")
    return {
        "cases": SAMPLES,
        "models": {k: v.removeprefix("sha256:")[:12] for k, v in versions.items()},
        "prices": PRICES,
        "runs": results,
    }


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
