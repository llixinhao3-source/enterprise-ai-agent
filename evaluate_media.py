"""Compare whole-plan accuracy on a fixed set of author-written examples."""

import json
import os
import time
from collections import Counter

from media_planning import ROOT, classify


def evaluate():
    cases = json.loads((ROOT / "media_cases.json").read_text())
    cases += json.loads((ROOT / "media_holdout.json").read_text())
    report = {"model_name": os.environ["MEDIA_MODEL"], "cases": len(cases)}
    for mode in ("rules", "model", "auto"):
        counts = Counter()
        errors = []
        usage = []
        start = time.monotonic()
        for group, text, expected in cases:
            choice, via = classify(text, mode, usage)
            counts[group] += int(choice == expected)
            if choice != expected:
                errors.append(
                    {"text": text, "expected": expected, "actual": choice, "via": via}
                )
        report[mode] = {
            "correct": sum(counts.values()),
            "correct_by_group": dict(counts),
            "calls": len(usage),
            "elapsed_ms": round((time.monotonic() - start) * 1000),
            "errors": errors,
        }
    return report


if __name__ == "__main__":
    print(json.dumps(evaluate(), ensure_ascii=False, indent=2))
