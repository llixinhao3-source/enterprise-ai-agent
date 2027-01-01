"""Reproducible preflight samples for the offline configuration demo."""

import json
import os
from contextlib import closing
from itertools import combinations
from unittest.mock import patch

import governance
import handover
import runtime
import workspace


def samples():
    people = {
        "demo.ops": {
            "sam": {"submitter": "s"},
            "bob": {"reviewer": "r"},
            "amy": {"reviewer": "q"},
        }
    }
    scope = workspace.scope.set("demo.ops")
    actor = governance.identity.set(("lead", "admin"))
    try:
        with (
            patch.dict(os.environ, WORKFLOW_MEMBERS=json.dumps(people)),
            closing(runtime.connect(":memory:")) as db,
        ):
            catalog = handover.catalog(db)
            for scene, template in catalog.items():
                extras = template["extras"]
                template["checks"] = [
                    handover.inspect(db, scene, list(selected), n, 90, 10)
                    for size in range(len(extras) + 1)
                    for selected in combinations(extras, size)
                    for n in range(template["minimum"], 4)
                ]
                assert all(
                    bool(row["blockers"]) == (row["approvals"] > 2)
                    for row in template["checks"]
                )
            return catalog
    finally:
        workspace.scope.reset(scope)
        governance.identity.reset(actor)


if __name__ == "__main__":
    print(json.dumps(samples(), indent=2, ensure_ascii=False))
