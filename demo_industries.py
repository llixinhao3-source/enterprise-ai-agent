"""Replay the public employee, approval, audit and cost APIs on synthetic data."""

import json
import os

from fastapi.testclient import TestClient

from api import app
from build_industries import PROFILES
from verify_reliability import SPACES, isolated, require


def run():
    with isolated() as members, TestClient(app) as c:
        members[SPACES[0]]["sam"]["reviewer"] = "demo-self-review"
        os.environ["WORKFLOW_MEMBERS"] = json.dumps(members)

        def call(path, body=None, who="sam", status=200, space=0):
            token = (
                next(iter(members[SPACES[space]][who].values()))
                if who != "self"
                else "demo-self-review"
            )
            r = c.request(
                "GET" if body is None else "POST",
                path,
                json=body,
                headers={"Authorization": "Bearer " + token},
            )
            require(
                r.status_code == status,
                f"{path} HTTP {r.status_code} expected {status}",
            )
            return r.json()

        def preview(text):
            return call("/intake/preview", {"text": text})

        def confirm(text, token):
            draft = preview(text)
            require(draft["state"] == "ready", str(draft))
            data = {"text": text, "signature": draft["signature"], "token": token}
            first = call("/intake/confirm", data)
            require(call("/intake/confirm", data) == first, "duplicate")
            return first["jobs"]

        results = {}
        for name, p in PROFILES.items():
            tests = []
            for field, expected in [
                ("request", "ready"),
                ("second", "ready"),
                ("missing", "ask"),
                ("stop", "stop"),
                ("question", "stop"),
                ("blocked", "stop"),
            ]:
                response = preview(p[field])
                require(response["state"] == expected, f"{name} {field}: {response}")
                tests.append(
                    {
                        "field": field,
                        "state": expected,
                        "message": response.get("message"),
                    }
                )
            results[name] = {"tests": tests}
        text = "；".join(p["request"].rstrip("。") for p in PROFILES.values())
        jobs = confirm(text, "industry-batch-001")
        require(len(jobs) == len(PROFILES), "failed split")
        for name, job in zip(PROFILES, jobs, strict=True):
            path = f"/jobs/{job}"
            p = PROFILES[name]
            before = call(path)
            require(
                before["scenario"] == name
                and before["status"] == "pending"
                and not before["attempts"],
                "unexpected writes",
            )
            require(before["approval"]["required"] == p["approvals"], "wrong threshold")
            require(before["context"]["citation"] == p["source"][0], "wrong source")
            call(path + "/decision", {"approved": True}, "self", 409)
            stages = [before["status"]]
            for i, actor in enumerate(["amy", "bob"][: p["approvals"]], 1):
                row = call(path + "/decision", {"approved": True}, actor)
                stages.append(row["status"])
                if i < p["approvals"]:
                    require(
                        not row["attempts"] and row["status"] == "pending",
                        "premature write",
                    )
                    call(path + "/decision", {"approved": True}, actor, 409)
            require(row["status"] == "done" and len(row["attempts"]) == 1, "not done")
            audit = [
                a["action"]
                for a in reversed(call("/audit?job=" + str(job), who="lead"))
            ]
            require(audit.count("approved") == p["approvals"], "missing votes")
            results[name].update(
                states=stages,
                citation=before["context"]["citation"],
                actions=[s[0] for s in row["steps"]],
                audit=audit,
            )
            rejected = confirm(p["second"], "industry-reject-" + name)[0]
            r = call(f"/jobs/{rejected}/decision", {"approved": False}, "amy")
            require(r["status"] == "rejected" and not r["attempts"], "rejection failed")
        call("/audit", who="sam", status=403)
        require(not call("/audit", who="lead", space=1), "crossed departments")
        for row in call("/operations", who="lead")["value"]["scenes"]:
            require(
                row["total"] == 2 and row["done"] == 1 and row["priced"] == 2,
                "missing ledger",
            )
            results[row["scene"]]["ledger"] = {
                k: row[k] for k in ("total", "done", "priced", "known_cny")
            }
        return results


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
