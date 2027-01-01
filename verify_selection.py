"""Two paired passes against real local planners through the isolated jobs API."""

import json
import os
from pathlib import Path
from unittest.mock import patch

import model_checks
import model_gateway
from selection_report import validate_cases
from verify_inference import PRICES, ROUTES, experiment
from verify_reliability import require

ROOT = Path(__file__).parent / "experiments/selection"


def run():
    cases = json.loads((ROOT / "cases.json").read_text())
    validate_cases(cases)
    versions = model_checks.identities(PRICES)
    runs = []
    with patch.dict(os.environ, PLANNER_COST_SCENES="", INFERENCE_ESCALATE_SIMPLE="0"):
        for mode in "abba":
            model = ROUTES[mode][0]["model"]
            with patch.dict(os.environ, INFERENCE_TIMEOUT_SECONDS="90"):
                model_gateway.generate(
                    model, "预热，请选择暂停", ["暂停", "仅主动作"], []
                )
            result = experiment(mode, 1, cases, diagnostic=True)
            for row in result["rows"]:
                require("error" not in row, "incomplete run")
                if row["usage"]:
                    require(
                        row["usage"]["model"] == model and row["prompt"] == "v1",
                        "unexpected model or prompt",
                    )
            runs.append({"model": model, "rows": result["rows"]})
    require(model_checks.identities(PRICES) == versions, "model changed")
    return {
        "versions": versions,
        "example_prices": PRICES,
        "cases": cases,
        "runs": runs,
    }


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
