"""On-demand review in a temporary department. No approvals or business writes."""

import json
from pathlib import Path

import model_checks
from verify_collaboration import CASES, PRICES, require, run_mode


def run():
    prior = json.loads(
        (Path(__file__).parent / "experiments/collaboration/results.json").read_text()
    )
    versions = model_checks.identities(PRICES)
    require(CASES == prior["cases"], "cases changed")
    ids = {m: v.removeprefix("sha256:")[:12] for m, v in versions.items()}
    require(ids == prior["models"], "different baseline models")
    report = run_mode("b", selective=True)
    require(model_checks.identities(PRICES) == versions, "models changed")
    return {
        "models": ids,
        "timeout": 12,
        "threshold": 1,
        "cooldown": 60,
        "selective": report,
    }


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
