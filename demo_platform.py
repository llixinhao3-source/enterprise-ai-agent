"""One request, two independent approval policies. Record only public synthetic fields."""

import json

from fastapi.testclient import TestClient

from api import app
from verify_reliability import SPACES, isolated, require

TEXT = "打印机卡纸，请报修；运单延误，请登记并另建工单"


def run():
    with isolated() as members, TestClient(app) as client:

        def call(path, body=None, who="sam", method=None, status=200, space=0):
            token = next(iter(members[SPACES[space]][who].values()))
            r = client.request(
                method or ("POST" if body is not None else "GET"),
                path,
                json=body,
                headers={"Authorization": "Bearer " + token},
            )
            require(
                r.status_code == status,
                f"{path}: HTTP {r.status_code}, expected {status}",
            )
            return r.json()

        preview = call("/intake/preview", {"text": TEXT})
        require(
            preview["state"] == "ready"
            and [d["reviews"] for d in preview["items"]] == [1, 2],
            "preview",
        )
        body = {
            "text": TEXT,
            "signature": preview["signature"],
            "token": "platform-demo-100",
        }
        ids = call("/intake/confirm", body)["jobs"]
        require(
            len(ids) == 2 and call("/intake/confirm", body)["jobs"] == ids, "duplicate"
        )

        def snapshot():
            rows = []
            for job, d in zip(ids, preview["items"], strict=True):
                r = call(f"/jobs/{job}")
                audit = call(f"/audit?job={job}", who="lead")
                rows.append(
                    {
                        "job": job,
                        "title": d["title"],
                        "scene": r["scenario"],
                        "text": r["text"],
                        "actions": d["actions"],
                        "steps": r["steps"],
                        "required": r["approval"]["required"],
                        "votes": r["approval"]["approved"],
                        "status": r["status"],
                        "attempts": len(r["attempts"]),
                        "citation": r["context"]["citation"],
                        "usage": len(r["context"]["usage"]),
                        "events": [a["action"] for a in reversed(audit)],
                    }
                )
            return rows

        stages = [snapshot()]
        for i, who in [(0, "amy"), (1, "amy"), (1, "bob")]:
            url = f"/jobs/{ids[i]}/decision"
            call(url, {"approved": True}, who)
            if i == 1 and who == "amy":
                call(url, {"approved": True}, who, status=409)
            stages.append(snapshot())
        require(
            [[r["attempts"] for r in stage] for stage in stages]
            == [[0, 0], [1, 0], [1, 0], [1, 1]],
            "premature execution",
        )
        require(all(r["status"] == "done" for r in stages[-1]), "incomplete")
        require(not call("/overview", who="other")["recent"], "foreign task")
        config = {
            "scene": "support",
            "extra": ["note"],
            "expected": 0,
            "approvals": 2,
            "samples": 10,
            "target": 90,
            "action": "save",
        }
        rev = call("/solution-delivery", config, "lead", "PUT")["revision"]
        alias = {
            "name": "设备服务助手",
            "revision": rev,
            "enabled": True,
            "expected": 0,
        }
        url = "/agents/support"
        call(url, alias, "sam", "PUT", 403)
        call(url, alias, "lead", "PUT")
        call(url, alias, "lead", "PUT", 409)
        agents = call("/agents")
        require(len(agents) == 1 and not call("/agents", space=1), "scope")
        a = agents[0]
        job = call(
            "/jobs",
            {"scenario": a["scene"], "revision": a["revision"], "text": a["example"]},
            status=201,
        )
        require(
            job["approval"]["required"] == 2 and job["status"] == "pending",
            "version binding",
        )
        call("/tools/ticket", {"enabled": False}, "lead", "PUT")
        require(
            not call("/agents") and call("/agents", who="lead")[0]["blockers"],
            "disabled tool",
        )
        call(url, alias | {"expected": 1, "enabled": False}, "lead", "PUT")
        call("/tools/ticket", {"enabled": True}, "lead", "PUT")
        require(not call("/agents"), "hidden agent")
        return {"request": TEXT, "stages": stages, "registered": a}


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
