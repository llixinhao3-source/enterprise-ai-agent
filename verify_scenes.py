"""Exercise the routed prompt gate in an isolated API, without executing tools."""

import json
import os
import sys
from unittest.mock import patch

import model_checks
from benchmark_routing import PRICES, ROUTES
from verify_reliability import isolated, require, server


def run():
    models = model_checks.identities(PRICES)
    results = {}
    with (
        isolated() as members,
        patch.dict(
            os.environ,
            MODEL_ROUTES=json.dumps(ROUTES),
            MODEL_PRICES=json.dumps(PRICES),
            AGENT_PLANNERS='{"default":"a"}',
            INFERENCE_ESCALATE_SIMPLE="0",
            INFERENCE_TIMEOUT_SECONDS="60",
            INFERENCE_REQUESTS_PER_MINUTE="90",
            PLANNER_PROMPT_CANDIDATE="v3",
        ),
        server(members, timeout=360) as (call, _),
    ):
        for scene in ("logistics", "training", "support", "operations"):
            call(
                "PUT",
                "/gateways/planners/" + scene,
                member="lead",
                body={"expected": 0, "simple": "a", "complex_route": "b"},
            )
            url = "/improvement/" + scene
            check = call(
                "PUT", url + "/evaluate", member="lead", body={"variant": "prompt"}
            )["check"]
            require(check["routed"] and not check["stale"], "unexpected proof")
            results[scene] = check
            print(
                scene,
                check["size"],
                [r["correct"] for r in check["results"]],
                check["reasons"],
                file=sys.stderr,
                flush=True,
            )
            if check["reasons"]:
                call(
                    "PUT",
                    url + "/release",
                    member="lead",
                    body={"revision": 0, "action": "promote", "run": check["id"]},
                    status=(409,),
                )
                continue

            def release(action, revision, url=url, check=check):
                return call(
                    "PUT",
                    url + "/release",
                    member="lead",
                    body={"revision": revision, "action": action, "run": check["id"]},
                )["active"]

            def sample(scene=scene):
                from routed_eval import CASES

                text = next(t for s, t, a in CASES if s == scene and a and len(a) > 1)
                job = call(
                    "POST",
                    "/jobs",
                    body={"scenario": scene, "text": text, "auto_plan": True},
                    status=201,
                )
                require(not job["attempts"], "unexpected tool")
                return job["context"]["selection"]

            trial = call(
                "PUT",
                url + "/rollout",
                member="lead",
                body={"action": "start", "run": check["id"], "percent": 0},
            )["rollout"]["history"][0]["id"]
            shadow = sample()
            require(not shadow["rollout"]["candidate"], "shadow served")
            call(
                "PUT",
                url + "/rollout",
                member="lead",
                body={"action": "stop", "trial": trial},
            )
            release("promote", 0)
            live = sample()
            require(
                call("GET", url, member="lead", space=1)["active"]["revision"] == 0,
                "crossed department",
            )
            release("rollback", 1)
            restored = sample()
            require(
                [s["prompt"] for s in [shadow, live, restored]] == ["v1", "v3", "v1"],
                "bad lifecycle",
            )
            check["lifecycle"] = [shadow, live, restored]
    require(models == model_checks.identities(PRICES), "models changed")
    return {
        "models": {k: v.removeprefix("sha256:")[:12] for k, v in models.items()},
        "scenes": results,
    }


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
