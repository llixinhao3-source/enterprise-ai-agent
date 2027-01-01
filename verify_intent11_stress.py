"""Exercise all existing challenge cases in the four supported workflows."""

import json
import os
from unittest.mock import patch

import decisions
from verify_challenge import assess, cases
from verify_reliability import isolated, require, server


def run():
    rows = []
    with (
        isolated() as members,
        patch.dict(
            os.environ,
            AGENT_EVIDENCE_FIRST="1",
            AGENT_RULES_FIRST="0",
            AGENT_CONFIRM_INTENT="0",
            AGENT_VERIFIER="",
            AGENT_PLANNERS='{"default":"a"}',
        ),
        server(members) as (call, _),
    ):
        for index, (scene, kind, text, expected) in enumerate(cases(), 1):
            if scene not in decisions.EVIDENCE["main"]:
                continue
            job = call(
                "POST",
                "/jobs",
                body={"scenario": scene, "text": text, "auto_plan": True},
                status=201,
            )
            c = job["context"]
            require(not job["attempts"] and not c["usage"], "unexpected execution")
            row = {
                "case": index,
                "kind": kind,
                "status": job["status"],
                "route": c["routing"]["path"],
                "question": c["question"],
                "actions": [k for k, _ in job["steps"]]
                if job["status"] == "pending"
                else [],
            }
            if c["intent"].get("field") == "correction":
                updated = call(
                    "POST",
                    f"/jobs/{job['id']}/clarify",
                    body={"answer": "确认办理"},
                    status=200,
                )
                require(
                    not updated["attempts"]
                    and updated["context"]["parent"] == job["id"],
                    "invalid follow-up",
                )
                row["confirmed"] = (
                    [k for k, _ in updated["steps"]]
                    if updated["status"] == "pending"
                    else []
                )
            rows.append({**row, "result": assess(expected, row)})
    return rows


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
