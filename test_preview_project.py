import os, json, unittest
from pathlib import Path
from unittest.mock import patch
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from verify_reliability import isolated, SPACES
import preview_project as project


@unittest.skipUnless(os.getenv("PREVIEW_LABS"), "requires V5 sibling projects")
class ProjectTests(unittest.TestCase):
    def setUp(self):
        ctx = isolated()
        self.members = ctx.__enter__()
        self.addCleanup(ctx.__exit__, None, None, None)
        app = FastAPI()
        app.include_router(project.router)
        self.client = TestClient(app)
        self.body = dict(text=project.settings()["brief"], token="sample-001")
        self.login("sam")

    def login(self, name, space=0):
        self.client.headers["Authorization"] = "Bearer " + next(
            iter(self.members[SPACES[space]][name].values())
        )

    def plan(self):
        return self.client.post("/projects/plan", json=self.body)

    def setup_job(self):
        result = self.plan()
        self.assertEqual(result.status_code, 200, result.text)
        self.path = "/projects/" + result.json()["id"]
        return result.json()

    def post(self, step):
        return self.client.post(self.path + "/" + step)

    def revoke(self):
        self.login("lead")
        self.assertEqual(
            self.client.post("/projects/access/revoke/project").status_code, 200
        )
        self.login("sam")

    def test_duplicate(self):
        data = self.setup_job()
        self.assertEqual(self.plan().json()["id"], data["id"])
        self.assertEqual([r["id"] for r in data["plan"]["refs"]], ["menu", "brand"])
        self.assertEqual(self.post("execute").status_code, 409)
        self.post("confirm")
        delivered = self.post("execute").json()
        self.assertEqual(delivered["receipt"]["seconds"], 15)
        self.assertEqual(self.post("execute").json(), delivered)
        video = self.client.get(self.path + "/file/video")
        self.assertEqual(project.digest(video.content), delivered["receipt"]["sha256"])
        self.revoke()
        self.assertEqual(self.client.get(self.path + "/file/video").status_code, 403)

    def test_access(self):
        self.setup_job()
        self.login("other")
        self.assertEqual(self.client.get(self.path).status_code, 403)
        self.login("sam", 1)
        self.assertEqual(self.plan().status_code, 403)

    def test_changed(self):
        self.setup_job()
        with patch.object(
            project,
            "settings",
            return_value=dict(project.settings(), version="changed"),
        ):
            self.assertEqual(self.post("confirm").status_code, 409)

    def test_queue_revoke(self):
        self.setup_job()
        self.post("confirm")
        self.revoke()
        self.assertEqual(self.post("execute").status_code, 403)

    def test_failure(self):
        self.setup_job()
        self.post("confirm")
        with patch.object(project, "invoke", side_effect=HTTPException(503, "test")):
            self.assertEqual(self.post("execute").status_code, 503)
        self.assertIsNone(self.client.get(self.path).json()["receipt"])
        self.assertEqual(self.post("execute").json()["receipt"]["attempt"], 2)

    def test_missing(self):
        policy = project.settings()
        policy["documents"][0]["active"] = False
        with patch.object(project, "settings", return_value=policy):
            self.assertEqual(self.plan().status_code, 409)

    def test_rework(self):
        call = project.invoke

        def flagged(tool, **kw):
            result = call(tool, **kw)
            if tool == "inspect":
                result["state"] = "local_change"
            return result

        with patch.object(project, "invoke", side_effect=flagged):
            self.assertEqual(self.setup_job()["status"], "rework")
            self.assertEqual(self.post("confirm").status_code, 409)

    def test_expired_worker(self):
        self.setup_job()
        self.post("confirm")
        # Simulate a process that died after claiming the job.
        with project.sqlite3.connect(
            os.environ["TASK_DB"] + ".lab.alpha.db.preview.db"
        ) as db:
            db.execute("UPDATE previews SET status='running',started=0,attempt=1")
        self.assertEqual(self.post("execute").json()["receipt"]["attempt"], 2)

    def test_revoke_before_commit(self):
        self.setup_job()
        self.post("confirm")
        invoke = project.invoke

        def revoke_on_return(tool, **kw):
            result = invoke(tool, **kw)
            self.revoke()
            return result

        with patch.object(project, "invoke", side_effect=revoke_on_return):
            self.assertEqual(self.post("execute").status_code, 403)
        with project.sqlite3.connect(
            os.environ["TASK_DB"] + ".lab.alpha.db.preview.db"
        ) as db:
            self.assertEqual(
                db.execute("SELECT status,video,receipt FROM previews").fetchone(),
                ("failed", None, None),
            )

    def test_conflicting_token(self):
        self.setup_job()
        self.body["text"] = "请给午后咖啡制作一条十五秒视频"
        self.assertEqual(self.plan().status_code, 409)
