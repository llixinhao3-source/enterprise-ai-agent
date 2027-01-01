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

    def configure_flow(self, stages):
        self.login("lead")
        cfg = self.get("catalog/info").json()
        return self.client.put(
            "/projects/catalog/assistant",
            json=dict(
                name="预检",
                expected=cfg["expected"],
                profiles=["clock"],
                sources=["manual"],
                tools=cfg["tools"],
                stages=stages,
                transitions=True,
            ),
        )

    def test_order_and_video(self):
        for bad in (
            ["search", "focus"],
            ["inspect", "inspect", "search"],
            ["inspect", "render", "search"],
        ):
            self.assertEqual(self.configure_flow(bad).status_code, 422)
        stages = ["inspect", "focus", "search"]
        self.assertEqual(self.configure_flow(stages).status_code, 200)
        self.login()
        task = self.plan("预检")
        self.assertEqual(task["plan"]["stages"], stages)
        self.assertEqual(
            [e["event"] for e in task["history"] if e["event"].endswith(":ok")],
            ["inspect:ok", "search:ok"],
        )
        key = task["id"]
        self.post(key + "/queue")
        self.login("amy")
        self.vote(key)
        self.assertTrue(p.once())
        self.login()
        receipt = self.get(key).json()["receipt"]
        self.assertEqual(receipt["effect"], "fade")
        self.assertEqual(receipt["frames"], 360)
        self.login("lead")
        result = self.get("catalog/outcomes").json()
        self.assertEqual(result["done"], 1)
        self.assertEqual(result["delivery_rate"], 100)
        self.assertEqual(result["points"], 4)

    def test_focus_before_search(self):
        self.assertEqual(
            self.configure_flow(["focus", "search", "inspect"]).status_code, 200
        )
        self.login()
        with (
            patch("project_pipeline.sharpness", return_value=1),
            patch.object(p, "dispatch") as call,
        ):
            task = self.plan("预检")
            call.assert_not_called()
        self.assertEqual(task["status"], "rework")
        self.assertEqual(self.post(task["id"] + "/queue").status_code, 409)
        self.assertEqual(self.get("catalog/outcomes").status_code, 403)
        self.login("lead")
        self.assertEqual(self.get("catalog/outcomes").json()["return_rate"], 100)

    def test_outcomes_scope(self):
        task = self.plan()
        self.login("lead")
        meter = self.get("catalog/outcomes").json()
        self.assertEqual(meter["pending"], 1)
        self.assertIsNone(meter["delivery_rate"])
        self.login("lead", "clock-guide", 1)
        self.assertEqual(self.get("catalog/outcomes").json()["total"], 0)
        self.login()
        self.post(task["id"] + "/queue")
        self.login("amy")
        self.vote(task["id"], False)
        self.login("lead")
        self.assertEqual(self.get("catalog/outcomes").json()["returned"], 1)

    def test_citation_binding(self):
        real = p.invoke

        def altered(tool, **kw):
            result = real(tool, **kw)
            if tool == "search":
                result[0]["source"] = "不同手册"
            return result

        with patch.object(p, "invoke", side_effect=altered):
            response = self.post("plan", text="制作挂钟上新短片", token="changed-ref")
        self.assertEqual(response.status_code, 409)

    def test_blank_middle_shot(self):
        from project_pipeline import validate_shots

        frame = bytes([10, 210]) * (90 * 160 // 2)
        validate_shots(frame * 3)
        with self.assertRaises(ValueError):
            validate_shots(frame + bytes(len(frame)) + frame)
        with self.assertRaises(ValueError):
            validate_shots(frame * 2)

    def deliver(self):
        key = self.plan()["id"]
        self.post(key + "/queue")
        self.login("amy")
        self.vote(key)
        self.assertTrue(p.once())
        self.login()
        return key

    def test_feedback(self):
        key = self.deliver()
        self.assertEqual(self.post(key + "/feedback", category="copy").status_code, 422)
        self.assertEqual(
            self.post(key + "/feedback", category="copy", note="检查文案").status_code,
            200,
        )
        self.assertEqual(
            self.post(key + "/feedback", category="accepted").status_code, 409
        )
        self.assertEqual(self.get("catalog/feedback").status_code, 403)
        self.login("lead", "clock-guide", 1)
        self.assertEqual(self.get("catalog/feedback").json(), [])
        self.login("lead")
        self.assertEqual(self.get("catalog/feedback").json()[0]["job"], key)
        self.assertEqual(
            self.post("catalog/feedback/" + key, action="已核对").status_code, 200
        )
        self.assertEqual(
            self.post("catalog/feedback/" + key, action="重复").status_code, 409
        )
        self.assertEqual(
            self.get("catalog/outcomes").json()["feedback"], {"resolved": 1}
        )
        self.login()
        self.assertEqual(self.get(key).json()["feedback"]["resolution"], "已核对")

    def test_draft_access(self):
        key = self.deliver()
        original = self.get(key + "/file/video").content
        endpoint = key + "/draft/color"
        with patch.dict(os.environ, PREVIEW_COMFY_PORT="18379"):
            with patch("project_media.submit", side_effect=TimeoutError):
                self.assertEqual(self.post(endpoint).status_code, 503)
            with patch(
                "project_media.submit", return_value=(b"sample", "synthetic")
            ) as service:
                self.assertEqual(self.post(endpoint).status_code, 200)
                self.assertEqual(self.post(endpoint).status_code, 200)
                service.assert_called_once()
            self.assertEqual(self.get(endpoint).content, b"sample")
            self.assertEqual(self.get(key + "/file/video").content, original)
            self.assertEqual(self.post(key + "/draft/generate").status_code, 403)
            self.login("lead")
            sha = self.get("assets/list").json()["photo"]
            self.post("assets/" + sha + "/revoke")
            self.login()
            self.assertEqual(self.get(endpoint).status_code, 403)

    def test_undelivered(self):
        key = self.plan()["id"]
        self.assertEqual(
            self.post(key + "/feedback", category="accepted").status_code, 409
        )
        self.assertEqual(self.post(key + "/draft/export").status_code, 403)

    def test_benchmark(self):
        from project_benchmark import cases, evaluate

        self.assertFalse({r[2] for r in cases()} & {r[2] for r in cases(True)})
        result = evaluate()
        self.assertEqual(result["negative_total"], 40)
        self.assertEqual(result["negative_refused"], 40)
        self.assertGreaterEqual(result["positive_correct"], 32)
        self.assertEqual(evaluate(holdout=True)["negative_refused"], 8)

    @unittest.skipUnless(
        os.getenv("PREVIEW_COMFY_TEST") == "1", "requires disposable ComfyUI"
    )
    def test_real_comfy(self):
        key = self.deliver()
        for kind in ("color", "export"):
            path = key + "/draft/" + kind
            self.assertEqual(self.post(path).status_code, 200)
            self.assertGreater(len(self.get(path).content), 1024)
        self.assertEqual(self.get(key).json()["status"], "done")

    def test_generation_contract(self):
        """Exercise image and script binding without claiming model inference."""
        import httpx, tempfile
        import project_media

        with tempfile.TemporaryDirectory() as tmp:
            graph = Path(tmp) / "trusted.json"
            graph.write_text(
                json.dumps(
                    {
                        "1": {"class_type": "LoadImage", "inputs": {"image": "$image"}},
                        "2": {
                            "class_type": "SyntheticVideoTest",
                            "inputs": {"text": "$script", "image": ["1", 0]},
                        },
                        "9": {"class_type": "SaveVideo", "inputs": {"video": ["2", 0]}},
                    }
                )
            )
            with (
                patch.dict(
                    os.environ,
                    PREVIEW_VIDEO_GRAPH=str(graph),
                    PREVIEW_COMFY_PORT="18379",
                ),
                patch("project_media.httpx.Client") as client,
            ):
                import re

                class Submitted(Exception):
                    pass

                def serve(path, **kwargs):
                    if path == "/upload/image":
                        filename = kwargs["files"]["image"][0]
                        return httpx.Response(
                            200,
                            json={"name": filename},
                            request=httpx.Request("POST", "http://localhost"),
                        )
                    self.assertEqual(path, "/prompt")
                    graph = kwargs["json"]["prompt"]
                    self.assertTrue(
                        re.fullmatch(
                            r"[a-f0-9]{32}\.png", graph["1"]["inputs"]["image"]
                        )
                    )
                    self.assertEqual(graph["2"]["inputs"]["text"], "第一幕\n第二幕")
                    raise Submitted

                client.return_value.__enter__.return_value.post.side_effect = serve
                with self.assertRaises(Submitted):
                    project_media.submit("generate", b"\x89PNG", ["第一幕", "第二幕"])
