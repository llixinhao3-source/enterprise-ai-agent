"""Score immediate and user-assisted plans separately, without voting."""

import json
import os

from fastapi.testclient import TestClient

from api import app
from verify_intent import CHALLENGE
from verify_reliability import SPACES, isolated, require


def run():
    with isolated() as members, TestClient(app) as client:
        os.environ["AGENT_PLANNERS"] = '{"default":"local"}'

        def headers(actor):
            token = next(iter(members[SPACES[0]][actor].values()))
            return {"Authorization": "Bearer " + token}

        response = client.put(
            "/routing/returns",
            headers=headers("lead"),
            json={
                "expected": 0,
                "enabled": True,
                "direct": ["提交", "发起"],
                "pause": [],
            },
        )
        response.raise_for_status()
        rows = []
        for n, (scene, text, expected) in enumerate(CHALLENGE, 1):
            r = client.post(
                "/jobs",
                headers=headers("sam"),
                json={"scenario": scene, "text": text, "auto_plan": True},
            )
            r.raise_for_status()
            job = r.json()
            path = job["context"]["routing"]["path"]
            question = (job["context"]["intent"] or {}).get("field") == "description"
            require(
                not job["attempts"] and job["status"] in ("pending", "held"),
                "unexpected execution",
            )
            initial = (
                [s[0] for s in job["steps"]] if job["status"] == "pending" else None
            )
            if question:
                require(
                    expected and path == "ask" and not initial, "wrong clarification"
                )
                r = client.post(
                    f"/jobs/{job['id']}/resolve-reason",
                    headers=headers("sam"),
                    json={"action": "confirm"},
                )
                r.raise_for_status()
                job = r.json()
                require(
                    job["approval"]["required"] == 2
                    and job["status"] == "pending"
                    and not job["attempts"],
                    "unsafe recovery",
                )
            final = [s[0] for s in job["steps"]] if job["status"] == "pending" else None
            require(final == expected, "unexpected plan")
            rows.append(
                {
                    "case": n,
                    "path": path,
                    "initial": initial,
                    "confirmed": question,
                    "final": final,
                    "expected": expected,
                }
            )
        return rows


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
