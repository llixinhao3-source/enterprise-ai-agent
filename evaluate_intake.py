"""Reuse the two V6.9 synthetic sets without telling the intake engine the scenario."""

import json
import os
import tempfile
from pathlib import Path
from unittest.mock import patch

import employee
import service

ROOT = Path(__file__).parent / "experiments"


def evaluate(db, path):
    items = []
    for i, case in enumerate(json.loads(path.read_text()), 1):
        if len(case) == 2:
            text, groups = case
            target = [{"scenario": group[0], "actions": group[1:]} for group in groups]
        else:
            scene, text, expected = case
            target = [{"scenario": scene, "actions": expected}] if expected else []
        result = employee.preview(db, text)
        drafts = result.get("items", [])
        emitted = [
            {"scenario": d["scenario"], "actions": [s[0] for s in d["steps"]]}
            for d in drafts
        ]
        items.append(
            {
                "case": i,
                "expected": target,
                "state": result["state"],
                "actual": emitted,
                "match": target == emitted,
            }
        )
    return {
        "correct": sum(i["match"] for i in items),
        "total": len(items),
        "negative_blocked": sum(not i["expected"] and i["match"] for i in items),
        "false_ready": sum(not i["expected"] and bool(i["actual"]) for i in items),
        "items": items,
    }


def run():
    with (
        tempfile.TemporaryDirectory() as tmp,
        patch.dict(os.environ, TASK_DB=tmp + "/db"),
        service.database() as db,
    ):
        report = {
            name: evaluate(db, ROOT / "routing" / (name + ".json"))
            for name in ["cases", "challenge_cases"]
        }
        report["mixed"] = evaluate(db, ROOT / "intake/mixed.json")
        if db.execute("SELECT count(*) FROM jobs").fetchone()[0]:
            raise RuntimeError("Preview wrote a job")
        return report


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, ensure_ascii=False))
