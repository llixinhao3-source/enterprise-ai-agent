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

    def test_mcp_queue(self):
        self.body["text"] = "请给新员工制作咖啡培训视频"
        with patch.dict(os.environ, PREVIEW_TRANSPORT="mcp"):
            data = self.setup_job()
            self.assertEqual(data["plan"]["routing"]["template"], "training")
            self.assertEqual(self.post("queue").json()["status"], "queued")
            self.post("queue")
            self.assertTrue(project.once())
            self.assertFalse(project.once())
            result = self.client.get(self.path).json()
            self.assertEqual(result["receipt"]["points"], 2)
            self.assertEqual(
                [
                    row["event"]
                    for row in result["history"]
                    if row["event"].endswith(":ok")
                ],
                ["search:ok", "inspect:ok", "render:ok"],
            )
            self.assertEqual(
                self.client.get("/projects/tasks/recent").json()[0]["id"], data["id"]
            )

    def test_queue_retry(self):
        self.setup_job()
        self.post("queue")
        with patch.object(project, "invoke", side_effect=HTTPException(503, "test")):
            self.assertTrue(project.once())
            self.assertFalse(project.once())
        with project.sqlite3.connect(
            os.environ["TASK_DB"] + ".lab.alpha.db.preview.db"
        ) as db:
            db.execute("UPDATE queue SET after=0")
        self.assertTrue(project.once())
        self.assertEqual(self.client.get(self.path).json()["receipt"]["attempt"], 2)

    def test_worker_rechecks(self):
        self.setup_job()
        self.post("queue")
        self.revoke()
        with patch.object(project, "invoke") as call:
            self.assertTrue(project.once())
            self.assertFalse(project.once())
            call.assert_not_called()

    def test_ambiguous(self):
        for text in (
            "咖啡新品培训视频",
            "帮我做个咖啡短片",
            "咖啡短片主题还没决定",
            "做30秒咖啡新品视频",
            "把咖啡新品视频发布到官网",
        ):
            self.body["text"] = text
            with (
                patch.dict(os.environ, PREVIEW_MODEL="planner"),
                patch("model_gateway.generate") as model,
            ):
                self.assertEqual(self.plan().status_code, 422)
                model.assert_not_called()

    def test_block_tool(self):
        policy = project.settings()
        policy["tools"] = ["search", "render"]
        with patch.object(project, "settings", return_value=policy):
            self.assertEqual(self.plan().status_code, 403)

    def test_publish(self):
        self.setup_job()
        path = "/projects/config/current"
        self.assertEqual(self.client.get(path).status_code, 403)
        self.login("lead")
        data = self.client.get(path).json()
        data.pop("revision")
        data["templates"]["holiday"] = dict(
            data["templates"]["launch"], terms=["节日"], title="节日问候", points=5
        )
        self.assertEqual(self.client.put(path, json=data).json()["revision"], 1)
        self.assertEqual(self.client.put(path, json=data).status_code, 409)
        self.login("sam")
        self.assertEqual(self.post("queue").status_code, 409)
        self.body.update(token="holiday-1", text="做个咖啡节日短片")
        self.assertEqual(self.setup_job()["plan"]["points"], 5)

    def test_invalid_publish(self):
        self.login("lead")
        path = "/projects/config/current"
        data = self.client.get(path).json()
        data.pop("revision")
        data["templates"]["training"]["sources"].append("hidden")
        self.assertEqual(self.client.put(path, json=data).status_code, 409)

    def test_meter(self):
        from preview_planner import estimate

        row = dict(model="example", input=1000, output=250)
        self.assertIsNone(estimate([row], {}))
        self.assertEqual(estimate([row], {"example": [2, 4]}), "0.003")

    def test_model_accounting(self):
        policy = project.settings()
        policy["prices"] = {"local-model": [2, 4]}

        def simulate(alias, prompt, choices, rows):
            rows.append(dict(model="local-model", input=1000, output=250))
            return "training"

        self.body["text"] = "请制作咖啡短片，给伙伴演示工作步骤"
        with (
            patch.dict(os.environ, PREVIEW_MODEL="demo"),
            patch.object(project, "settings", return_value=policy),
            patch("model_gateway.generate", side_effect=simulate),
        ):
            self.assertEqual(self.setup_job()["plan"]["routing"]["via"], "model")
            self.plan()
            data = self.client.get("/projects/tasks/usage").json()
            self.assertEqual(
                data,
                dict(calls=1, input=1000, output=250, unpriced=0, priced_cny="0.003"),
            )
