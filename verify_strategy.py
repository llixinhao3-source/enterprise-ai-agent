"""Run the optional multi-action review policy against the V9.5 synthetic cohort."""

import json
import os
from pathlib import Path
from unittest.mock import patch

import model_checks
from verify_economics import SAMPLES
from verify_inference import PRICES, experiment
from verify_reliability import require


def run():
    source = Path(__file__).parent / "experiments/economics/results.json"
    baseline = json.loads(source.read_text())
    require(
        baseline["cases"] == SAMPLES and PRICES == baseline["prices"],
        "different questions or prices",
    )
    versions = model_checks.identities(PRICES)
    require(
        {k: v.removeprefix("sha256:")[:12] for k, v in versions.items()}
        == baseline["models"],
        "model mismatch",
    )
    with patch.dict(os.environ, INFERENCE_ESCALATE_SIMPLE="0"):
        result = experiment(
            "adaptive", 2, SAMPLES, diagnostic=True, hybrid=True, complex_review=True
        )
    require(versions == model_checks.identities(PRICES), "models changed")
    for r in result["rows"]:
        if r.get("usage"):
            require(r["prompt"] == "v1", "unexpected prompt")
    return {"models": baseline["models"], "run": result}


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
