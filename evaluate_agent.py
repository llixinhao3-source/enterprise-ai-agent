"""Run real processes against a disposable DB, without approving any writes."""

import json, os, tempfile, time, sys
from pathlib import Path
from unittest.mock import patch
import service


def evaluate(suite="evaluation"):
    cases = json.loads((service.ROOT / f"business/{suite}.json").read_text())
    rows = []
    with (
        tempfile.TemporaryDirectory() as tmp,
        patch.dict(os.environ, TASK_DB=str(Path(tmp) / "eval.db"), LOCAL_MODEL=""),
    ):
        for scenario, text, gold in cases:
            start = time.monotonic()
            job = service.inspect_job(service.propose(scenario, text))
            ctx = job["context"]
            chosen = ctx["citation"] if job["status"] == "pending" else None
            rows.append(
                dict(
                    scenario=scenario,
                    text=text,
                    gold=gold,
                    status=job["status"],
                    citation=ctx["citation"],
                    correct=chosen == gold
                    and (gold is not None or job["status"] == "held"),
                    ms=round((time.monotonic() - start) * 1000),
                    usage=ctx["usage"],
                )
            )

    def score(positive):
        group = [r for r in rows if bool(r["gold"]) == positive]
        return dict(correct=sum(r["correct"] for r in group), total=len(group))

    return dict(
        method=ctx["method"],
        positive=score(True),
        negative=score(False),
        input_tokens=sum(u["input"] for r in rows for u in r["usage"]),
        cases=rows,
    )


if __name__ == "__main__":
    print(
        json.dumps(
            evaluate("unseen" if "--unseen" in sys.argv else "evaluation"),
            ensure_ascii=False,
            indent=2,
        )
    )
