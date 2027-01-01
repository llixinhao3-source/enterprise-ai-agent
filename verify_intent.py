"""Replay fixed forms through the HTTP planner without approving any job."""

import json
from pathlib import Path

from verify_inference import experiment

ROOT = Path(__file__).parent / "experiments"
CASES = json.loads((ROOT / "intent/cases.json").read_text())
CHALLENGE = json.loads((ROOT / "intent/challenge.json").read_text())
OLD = json.loads((ROOT / "industries/repeat.json").read_text())["cases"]


if __name__ == "__main__":
    report = {}
    for label, cases in (
        ("original", OLD),
        ("additional", CASES),
        ("challenge", CHALLENGE),
    ):
        report[label] = experiment("adaptive", 2, cases, diagnostic=True, hybrid=True)
    print(json.dumps(report, ensure_ascii=False, indent=2))
