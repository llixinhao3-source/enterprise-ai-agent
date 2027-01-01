import os, json, unittest
from pathlib import Path
from unittest.mock import patch
from fastapi import FastAPI
from fastapi.testclient import TestClient
from verify_reliability import isolated, SPACES
import preview_project as p


@unittest.skipUnless(os.getenv("PREVIEW_LABS"), "requires adapters")
class Center(unittest.TestCase):
    def setUp(self):
        ctx = isolated()
        self.members = ctx.__enter__()
        self.addCleanup(ctx.__exit__, None, None, None)
        env = patch.dict(
            os.environ, PREVIEW_PROJECTS=str(Path("business/projects").resolve())
        )
        env.start()
        self.addCleanup(env.stop)
        app = FastAPI()
        app.include_router(p.router)
        self.client = TestClient(app)
        self.login()

    def login(self, user="sam", project="clock-store", space=0):
        self.client.headers.update(
            {
                "Authorization": "Bearer "
                + next(iter(self.members[SPACES[space]][user].values())),
                "X-Project": project,
            }
        )

    def get(self, path):
        return self.client.get("/projects/" + path)

    def post(self, path, **body):
        return self.client.post("/projects/" + path, json=body)

    def plan(self, assistant="", token="preview-007"):
        brief = self.get("options/current/brief").json()["brief"]
        rsp = self.post("plan", text=brief, token=token, assistant=assistant)
        self.assertEqual(rsp.status_code, 200, rsp.text)
        return rsp.json()

    def vote(self, key, approved=True):
        return self.post(
            f"reviews/{key}/vote",
            approved=approved,
            note="已经核对" if approved else "退回修改",
        )

    def test_partition(self):
        a = self.plan()
        self.assertEqual(len(self.get("catalog/spaces").json()), 2)
        self.login(project="clock-guide")
        self.assertEqual(self.get("catalog/info").status_code, 403)
        self.login(project="clock-guide", space=1)
        b = self.plan()
        self.assertNotEqual(a["plan"]["lines"], b["plan"]["lines"])
        self.assertEqual(self.get(a["id"]).status_code, 404)
        self.login(project="cafe-summer")
        self.assertNotEqual(self.plan()["id"], a["id"])

    def test_review(self):
        key = self.plan()["id"]
        self.assertEqual(self.post(key + "/confirm").json()["status"], "review")
        self.assertEqual(self.post(key + "/execute").status_code, 409)
        self.assertEqual(self.post(key + "/queue").json()["status"], "review")
        self.assertFalse(p.once())
        self.assertEqual(self.vote(key).status_code, 403)
        self.login("amy")
        self.assertEqual(self.get("reviews/open").json()[0]["id"], key)
        self.assertEqual(self.get(key + "/file/image").status_code, 200)
        self.assertEqual(self.vote(key).json()["status"], "queued")
        self.assertEqual(self.vote(key).status_code, 409)
        self.assertTrue(p.once())
        self.login()
        self.assertEqual(self.get(key).json()["status"], "done")
        self.assertEqual(self.get(key + "/file/video").status_code, 200)

    def test_reject(self):
        key = self.plan()["id"]
        self.post(key + "/queue")
        self.login("amy")
        self.vote(key, False)
        self.login()
        self.assertEqual(self.post(key + "/queue").status_code, 409)
        self.assertEqual(self.get(key).json()["decision"]["note"], "退回修改")

    def test_asset(self):
        key = self.plan()["id"]
        self.post(key + "/queue")
        self.login("amy")
        self.vote(key)
        self.login("lead")
        sha = self.get("assets/list").json()["photo"]
        self.assertEqual(self.post("assets/" + sha + "/revoke").status_code, 200)
        p.once()
        self.login()
        self.assertEqual(self.get(key + "/file/image").status_code, 403)
        self.login(project="clock-guide", space=1)
        self.assertEqual(self.plan()["status"], "pending")

    def test_agent(self):
        self.login("lead")
        cfg = self.get("catalog/info").json()
        body = dict(
            name="审稿",
            expected=cfg["expected"],
            profiles=["clock"],
            sources=["manual"],
            tools=["search", "inspect"],
            review=True,
        )
        url = "/projects/catalog/assistant"
        self.assertEqual(
            self.client.put(url, json=dict(body, sources=["hidden"])).status_code, 403
        )
        self.assertEqual(self.client.put(url, json=body).status_code, 200)
        self.assertEqual(self.client.put(url, json=body).status_code, 409)
        self.login()
        key = self.plan("审稿")["id"]
        self.assertEqual(self.post(key + "/confirm").status_code, 403)
        self.assertEqual(self.post(key + "/queue").status_code, 403)

    def test_model(self):
        self.login("lead")
        self.assertEqual(self.post("catalog/models/missing").status_code, 404)

        def generate(alias, prompt, choices, usage):
            usage.append(dict(model="sample", input=9, output=1))
            return "ready"

        with (
            patch.dict(
                os.environ,
                MODEL_ROUTES=json.dumps(
                    {"test": [dict(model="sample", protocol="chat")]}
                ),
            ),
            patch("model_gateway.generate", side_effect=generate),
        ):
            self.assertTrue(self.post("catalog/models/test").json()["ready"])
            result = self.get("catalog/models").json()
            self.assertEqual(result["tokens"], 10)
            self.assertEqual(result["registered"], ["test"])
        self.assertEqual(self.get("catalog/models").json()["registered"], [])
