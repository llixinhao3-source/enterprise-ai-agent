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

    def test_replay_revisions(self):
        key = self.deliver()
        route = "catalog/checks/" + key
        self.post(key + "/feedback", category="source", note="核对文件")
        self.assertEqual(self.post(route).status_code, 403)
        self.login("lead")
        self.assertEqual(self.post(route).status_code, 409)
        self.post("catalog/feedback/" + key, action="已处理")
        self.assertTrue(self.post(route).json()["passed"])
        policy = json.loads(Path("business/projects/clock-store.json").read_text())
        policy["documents"][0]["text"] = "变更后的资料"
        with patch.object(p, "settings", return_value=policy):
            result = self.post(route).json()
            self.assertEqual(result["revision"], 2)
            self.assertFalse(result["passed"])
        rows = self.get("catalog/checks").json()
        self.assertEqual([r["passed"] for r in rows], [0, 1])
        self.assertNotEqual(rows[0]["policy"], rows[1]["policy"])
        self.login("lead", "clock-guide", 1)
        self.assertEqual(self.get("catalog/checks").json(), [])

    def test_local_media(self):
        key = self.deliver()
        expected = self.get(key + "/file/video").content
        for kind, content_type in [("cover", "image/png"), ("motion", "video/mp4")]:
            route = key + "/draft/" + kind
            self.assertEqual(self.post(route).status_code, 200)
            self.assertEqual(self.get(route).headers["content-type"], content_type)
        self.assertEqual(self.get(key + "/file/video").content, expected)

    def test_monthly_cap(self):
        import project_controls as pc
        import project_store
        from fastapi import HTTPException

        policy = dict(
            routing=dict(
                monthly=4,
                cutoff=2,
                short="semantic",
                long="planner",
                units={"semantic": 1, "planner": 3},
            )
        )
        with project_store.transaction("clock-test") as db:
            aliases = ["planner", "semantic"]
            self.assertEqual(pc.choose(db, policy, "long", aliases, "a"), "planner")
            self.assertEqual(pc.choose(db, policy, "long", aliases, "b"), "semantic")
            with self.assertRaises(HTTPException) as caught:
                pc.choose(db, policy, "Hi", aliases, "c")
            self.assertEqual(caught.exception.status_code, 429)
            self.assertEqual(pc.balance(db, policy)["remaining"], 0)
            with patch.object(pc.time, "strftime", return_value="2099-06"):
                self.assertEqual(pc.balance(db, policy)["remaining"], 4)

    def test_rules_skip_budget(self):
        with (
            patch.dict(os.environ, PREVIEW_MODEL="auto"),
            patch("project_controls.choose") as call,
        ):
            self.assertEqual(self.plan()["plan"]["routing"]["via"], "rules")
            call.assert_not_called()

    def test_industry_checks(self):
        self.login(project="time-class")
        self.assertEqual(self.get("catalog/info").status_code, 403)
        self.login(project="time-class", space=1)
        lesson = self.plan()["plan"]
        self.assertFalse(lesson["review"])
        public = self.post(
            "plan", text="制作公开课钟表认读教学短片", token="lesson-1234"
        )
        self.assertEqual(public.status_code, 200, public.text)
        self.assertTrue(public.json()["plan"]["review"])
        with patch("preview_planner.select") as select:
            resp = self.post(
                "plan", text="制作钟表认读教学短片并列出学生 姓名", token="lesson-1235"
            )
            self.assertEqual(resp.status_code, 422)
            select.assert_not_called()
        self.login(project="shift-brief", space=1)
        job = self.plan()
        self.assertNotEqual(job["plan"]["lines"], lesson["lines"])
        self.assertTrue(job["plan"]["checks"][-1]["review"])
        self.assertEqual(self.post(job["id"] + "/queue").json()["status"], "review")
        self.assertEqual(self.post(job["id"] + "/execute").status_code, 409)

    def test_plugins_fail_closed(self):
        from project_plugins import run
        from fastapi import HTTPException

        rule = dict(name="evidence", items=["manual"], reason="需手册")
        for rows in [
            [rule, rule],
            [dict(rule, name="missing")],
            [dict(rule, items=[])],
            [dict(rule, phase="input")],
        ]:
            with self.assertRaises(HTTPException):
                run(dict(checks=rows), "input", "")
        with self.assertRaises(HTTPException):
            run(dict(checks=[rule]), "proposal", "", [dict(id="other")])

    def test_queue_monitor(self):
        self.assertEqual(self.get("catalog/health").status_code, 403)
        key = self.plan()["id"]
        self.post(key + "/queue")
        self.login("amy")
        self.vote(key)
        self.login("lead")
        self.assertEqual(self.get("catalog/health").json()["waiting"], 1)
        self.login("lead", "cafe-summer")
        self.assertEqual(self.get("catalog/health").json()["waiting"], 0)

    def test_queue_alerts(self):
        import sqlite3, project_store, project_health
        from contextlib import closing

        with closing(sqlite3.connect(":memory:")) as db:
            db.row_factory = sqlite3.Row
            db.executescript(project_store.DDL)
            for key, state, start, queued in [
                ("expired", "running", 800, 790),
                ("slow", "running", 900, 880),
                ("retry", "failed", 990, 990),
                ("manual", "running", 880, None),
                ("backlog", "queued", None, 900),
                ("failed", "failed", 950, None),
            ]:
                db.execute(
                    "INSERT INTO previews(id,status,started) VALUES(?,?,?)",
                    (key, state, start),
                )
                if queued:
                    db.execute(
                        "INSERT INTO queue(id,queued,after) VALUES(?,?,?)",
                        (key, queued, 1001 if key == "retry" else 0),
                    )
            with patch("project_health.time.time", return_value=1000):
                data = project_health.snapshot(db)
            self.assertEqual(data["oldest_seconds"], 100)
            self.assertEqual(
                [a["reason"] for a in data["alerts"]],
                ["failed", "expired", "backlog", "slow", "retry", "manual"],
            )

    def test_purpose_branches(self):
        self.login("lead", "cafe-summer")
        cfg = self.get("catalog/info").json()

        def save(branches):
            return self.client.put(
                "/projects/catalog/assistant",
                json=dict(
                    name="运营",
                    expected=cfg["expected"],
                    profiles=cfg["profiles"],
                    sources=cfg["sources"],
                    tools=cfg["tools"],
                    review=False,
                    branches=branches,
                ),
            )

        for invalid in [{"absent": "draft"}, {"launch": "skip"}]:
            self.assertEqual(save(invalid).status_code, 422)
        self.assertEqual(
            save({"launch": "draft", "training": "review"}).status_code, 200
        )
        self.login(project="cafe-summer")
        draft = self.plan("运营")
        self.assertNotIn("render", draft["plan"]["tools"])
        self.assertEqual(self.post(draft["id"] + "/queue").status_code, 403)
        job = self.post(
            "plan", assistant="运营", token="training-001", text="制作咖啡培训短片"
        ).json()
        self.assertEqual(self.post(job["id"] + "/queue").json()["status"], "review")
        self.assertEqual(self.post(job["id"] + "/execute").status_code, 409)
        self.login("lead", "cafe-summer")
        ops = self.get("catalog/outcomes").json()["operations"]
        self.assertEqual(
            (ops["confirmed"], ops["review_rate"], ops["completion_rate"]), (1, 100, 0)
        )
        self.assertIsNone(ops["approval_seconds"])
        self.assertIsNone(ops["estimated_cny"])

    def test_quality_budget(self):
        import project_controls as pc, project_store
        from fastapi import HTTPException

        config = json.loads(Path("business/preview_project.json").read_text())
        policy = config["routing"]
        policy["monthly"] = 4
        routes = {
            k: [dict(protocol="ollama", model=v)]
            for k, v in policy["quality"]["models"].items()
        }
        with (
            patch("model_gateway.routes", return_value=routes),
            project_store.transaction("quality-test") as db,
        ):
            trace = {}
            self.assertEqual(
                pc.choose(db, config, "店员练习", routes, "a", trace), "planner"
            )
            self.assertEqual(trace["score"], 80)
            with self.assertRaises(HTTPException) as denied:
                pc.choose(db, config, "店员练习", routes, "b")
            self.assertEqual(denied.exception.status_code, 429)
            self.assertEqual(
                pc.choose(db, config, "顾客" + "新口味" * 10, routes, "c"), "semantic"
            )
            routes["semantic"][0]["model"] = "unrated"
            with self.assertRaises(HTTPException) as missing:
                pc.choose(db, config, "顾客", routes, "d")
            self.assertEqual(missing.exception.status_code, 409)
            self.assertEqual(pc.balance(db, config)["used"], 4)

    def test_lifecycle(self):
        import project_controls, project_store

        with project_store.transaction("operations-test") as db:
            for key, ev, t in [
                ("a", "submitted", 10),
                ("a", "approved", 17),
                ("a", "delivered", 32),
                ("b", "confirmed", 40),
                ("b", "delivered", 46),
                ("c", "pending", 5),
            ]:
                db.execute(
                    "INSERT INTO events(job,event,at) VALUES(?,?,?)", (key, ev, t)
                )
            ops = project_controls.operations(db)
            self.assertEqual(
                (
                    ops["review_rate"],
                    ops["completion_rate"],
                    ops["median_seconds"],
                    ops["approval_seconds"],
                ),
                (50, 100, 14, 7),
            )

    def test_quality_calibration(self):
        import csv

        cfg = json.loads(Path("business/preview_project.json").read_text())
        with open("experiments/preview9/development.tsv") as f:
            rows = [
                r
                for r in csv.DictReader(f, delimiter="\t")
                if r["project"] == cfg["project"] and r["rules"] == "clarify"
            ]
        for group, expected in zip(
            cfg["routing"]["quality"]["groups"], ["training", "launch"], strict=True
        ):
            sample = [r for r in rows if r["expected"] == expected]
            self.assertEqual(len(sample), 10)
            for alias, column in [("semantic", "bge"), ("planner", "qwen")]:
                self.assertEqual(
                    group["scores"][alias],
                    100 * sum(r[column] == expected for r in sample) / len(sample),
                )

    def test_operations_cost_coverage(self):
        import project_controls, project_store

        with project_store.transaction("plan-cost-test") as db:
            for key, estimate in [("a", "0.012"), ("b", None), ("probe", "2.50")]:
                db.execute(
                    "INSERT INTO inference(key,usage,estimate) VALUES(?,?,?)",
                    (key, json.dumps([dict(model="test")]), estimate),
                )
            db.execute("INSERT INTO previews(id) VALUES('a')")
            self.assertEqual(project_controls.operations(db)["estimated_cny"], "0.012")
            db.execute("INSERT INTO previews(id) VALUES('b')")
            ops = project_controls.operations(db)
            self.assertEqual(ops["calls"], 2)
            self.assertEqual(ops["unpriced_plans"], 1)
            self.assertIsNone(ops["estimated_cny"])

    def release_request(self):
        self.login("lead")
        cfg = self.get("catalog/info").json()
        return dict(
            name="陈列助手",
            expected=cfg["expected"],
            profiles=cfg["profiles"],
            tools=cfg["tools"],
            sources=cfg["sources"],
            review=False,
        )

    def test_release_lifecycle(self):
        key = self.plan()["id"]
        old = self.plan(token="pending-002")["id"]
        self.assertEqual(self.post(key + "/queue").json()["status"], "review")
        body = self.release_request()
        before = self.get("catalog/versions").json()
        self.assertEqual(before["revision"], 0)
        test = self.post("catalog/versions/test", **body).json()
        self.assertEqual(test["results"][0]["rule"], "人工审批")
        self.assertEqual(self.get("catalog/versions").json()["draft"]["id"], test["id"])
        self.login()
        self.assertEqual(self.get("catalog/info").json()["assistants"], {})
        url = "catalog/versions/publish/" + test["id"]
        self.assertEqual(self.post(url).status_code, 403)
        self.login("lead")
        self.assertEqual(self.post(url).status_code, 200)
        self.assertEqual(self.post(url).status_code, 409)
        self.login()
        self.assertEqual(self.post(old + "/confirm").status_code, 409)
        self.assertIn(key, [r["id"] for r in self.get("tasks/recent").json()])
        self.login("amy")
        self.assertEqual(self.get("reviews/open").json()[0]["id"], key)
        self.assertEqual(self.get(key + "/file/image").status_code, 200)
        self.assertEqual(self.vote(key).status_code, 200)
        cfg = self.release_request()
        undo = "catalog/versions/restore"
        self.assertEqual(
            self.post(undo, target=0, expected=body["expected"]).status_code, 409
        )
        self.assertEqual(
            self.post(undo, target=0, expected=cfg["expected"]).status_code, 200
        )
        self.assertEqual(self.get("catalog/info").json()["assistants"], {})
        self.assertEqual(self.get("catalog/versions").json()["revision"], 2)
        self.assertTrue(p.once())
        self.login()
        self.assertEqual(self.get(key).json()["receipt"]["attempt"], 1)
        self.login("lead")
        expected = self.get("catalog/info").json()["expected"]
        self.assertEqual(self.post(undo, target=1, expected=expected).status_code, 200)
        self.assertIn(body["name"], self.get("catalog/info").json()["assistants"])
        self.login()
        self.assertEqual(self.get(key + "/file/video").status_code, 200)
        self.login("lead")
        sha = self.get("assets/list").json()["photo"]
        self.post("assets/" + sha + "/revoke")
        self.assertEqual(self.post(undo, target=1, expected=expected).status_code, 403)
        self.login()
        self.assertEqual(self.get(key + "/file/video").status_code, 403)

    def test_replaced_draft(self):
        body = self.release_request()
        first = self.post("catalog/versions/test", **body).json()
        second = self.post(
            "catalog/versions/test", **dict(body, branches={"clock": "draft"})
        ).json()
        self.assertEqual(second["results"][0]["rule"], "只生成方案")
        self.assertEqual(
            self.post("catalog/versions/publish/" + first["id"]).status_code, 409
        )
        self.login("lead", "clock-guide", 1)
        self.assertIsNone(self.get("catalog/versions").json()["draft"])
        self.assertEqual(
            self.post("catalog/versions/publish/" + second["id"]).status_code, 409
        )
        self.login("lead")
        self.assertEqual(
            self.post("catalog/versions/publish/" + second["id"]).status_code, 200
        )
        self.assertEqual(
            self.get("catalog/info").json()["assistants"][body["name"]]["branches"],
            {"clock": "draft"},
        )

    def test_department_budget(self):
        self.assertEqual(self.get("catalog/operations").status_code, 403)
        self.login("lead")
        result = self.get("catalog/operations").json()
        self.assertEqual(len(result["projects"]), 2)
        self.assertEqual(result["cap"], 200)
        self.assertEqual(result["benchmark"]["overall"]["total"], 180)
        self.login("lead", "clock-guide", 1)
        self.assertEqual(len(self.get("catalog/operations").json()["projects"]), 3)
        import project_controls, project_store

        with project_store.transaction("usage-test") as db:
            config = dict(project="test", routing=dict(monthly=5))
            month = project_controls.balance(db, config)["period"]
            for key in ("one", "two"):
                db.execute(
                    "INSERT INTO credits VALUES(?,?,?,?)", (key, month, "semantic", 2)
                )
            db.execute("INSERT INTO previews(id,status) VALUES('one','done')")
            meter = project_controls.monthly_usage(db, config)
            self.assertEqual(meter["units_per_delivery"], 4)
            self.assertTrue(meter["warning"])

    def test_template_history_and_trace(self):
        key = self.plan()["id"]
        self.post(key + "/queue")
        self.assertEqual(self.get("catalog/traces").status_code, 403)
        self.login("lead")
        old = self.get("config/history").json()["current"]
        old.pop("revision")
        old["templates"]["clock"]["title"] = "时钟陈列"
        test = self.post("config/test", **old)
        self.assertEqual(test.status_code, 200, test.text)
        self.assertEqual(self.get("config/history").json()["current"]["revision"], 0)
        url = "config/publish/" + test.json()["id"]
        self.assertEqual(self.post(url).json()["revision"], 1)
        self.assertEqual(self.post(url).status_code, 409)
        self.assertEqual(self.post("config/test", **old).status_code, 409)
        history = self.get("config/history").json()
        self.assertEqual(history["items"][-1]["revision"], 0)
        self.login("amy")
        self.assertEqual(self.get("reviews/open").json()[0]["id"], key)
        self.assertEqual(self.vote(key).status_code, 200)
        self.login("lead")
        trial = self.post(
            "config/test",
            expected=history["current"]["expected"],
            templates=history["items"][-1]["templates"],
        ).json()
        self.assertEqual(
            self.post("config/publish/" + trial["id"]).json()["revision"], 2
        )
        self.assertTrue(p.once())
        trace = self.get("catalog/traces/" + key).json()
        self.assertEqual(trace["edition"], 0)
        self.assertEqual(trace["state"], "done")
        self.assertNotIn("已经核对", json.dumps(trace, ensure_ascii=False))
        events = [e["event"] for e in trace["events"]]
        self.assertEqual(events[0], "received")
        self.assertEqual(events.count("delivered"), 1)
        self.assertLess(events.index("approved"), events.index("render:start"))
        self.login("lead", "cafe-summer")
        self.assertEqual(self.get("catalog/traces/" + key).status_code, 404)
        self.login()
        self.assertEqual(self.get(key + "/file/video").status_code, 200)
        self.login("lead")
        self.post("assets/" + self.get("assets/list").json()["photo"] + "/revoke")
        self.assertEqual(self.get("catalog/traces/" + key).status_code, 403)
        self.assertEqual(self.get("config/history").status_code, 403)

    def test_uncertain_retry(self):
        self.login(project="cafe-summer")
        text = "咖啡短片讲给新来的吧台同事看"
        for i, (gap, choice, reason) in enumerate(
            [
                (0.08, "launch", "intent_conflict"),
                (0.001, "training", "low_gap"),
                (None, "training", "missing_gap"),
            ]
        ):

            def simulate(alias, prompt, choices, rows):
                rows.append(
                    dict(
                        model="bge-small-zh-v1.5",
                        alias=alias,
                        input=8,
                        output=1,
                        decision_gap=gap,
                    )
                )
                return choice

            with (
                patch.dict(os.environ, PREVIEW_MODEL="semantic"),
                patch("model_gateway.generate", side_effect=simulate),
                patch.object(p, "dispatch") as tools,
            ):
                r = self.post("plan", text=text, token=f"gate-000{i}")
                self.assertEqual(r.status_code, 422, r.text)
                key = r.json()["detail"]["request_id"]
                tools.assert_not_called()
            self.login("lead", "cafe-summer")
            trace = self.get("catalog/traces/" + key).json()
            self.assertEqual(trace["usage"][0]["gate"]["result"], reason)
            self.assertNotIn(text, json.dumps(trace, ensure_ascii=False))
            self.login(project="cafe-summer")
        with patch("model_gateway.generate") as model:
            job = self.post(
                "plan", text=text + "，用途为培训", token="retry-001", retry_of=key
            ).json()
            self.assertEqual(job["plan"]["routing"]["template"], "training")
            model.assert_not_called()
        self.login("lead", "cafe-summer")
        self.assertEqual(self.get("catalog/traces/" + job["id"]).json()["parent"], key)
        self.login()
        self.assertEqual(
            self.post(
                "plan", text="挂钟上新短片", token="other-001", retry_of=key
            ).status_code,
            409,
        )

    def test_matrix_replay(self):
        import csv, preview_planner

        cfg = json.loads(Path("business/preview_project.json").read_text())
        with open("experiments/preview14/matrix.tsv") as f:
            rows = list(csv.DictReader(f, delimiter="\t"))
        self.assertEqual(len(rows), 160)
        for r in rows:
            if r["project"] != "cafe-summer":
                continue
            for k, name in [
                ("planner", "Qwen2.5-0.5B-Instruct"),
                ("semantic", "bge-small-zh-v1.5"),
            ]:
                if not r[k + "_gap"]:
                    continue
                item = dict(model=name, decision_gap=float(r[k + "_gap"]))
                picked = r[k + "_raw"]
                ask = preview_planner.confidence(cfg, r["text"], picked, [item])
                self.assertEqual("clarify" if ask else picked, r[k])
                self.assertEqual(item["gate"]["result"], r[k + "_gate"])

    def test_restore_evaluated_templates(self):
        self.login("lead", "cafe-summer")
        base = self.get("config/current").json()
        templates = json.loads(json.dumps(base["templates"]))
        templates["launch"]["points"] += 1

        def publish(expected, items):
            key = self.post("config/test", expected=expected, templates=items).json()[
                "id"
            ]
            return self.post("config/publish/" + key).json()

        changed = publish(base["expected"], templates)

        def infer(alias, prompt, choices, usage):
            usage.append(
                dict(
                    alias=alias,
                    model="bge-small-zh-v1.5",
                    input=10,
                    output=0,
                    decision_gap=0.08,
                )
            )
            return "launch"

        text = "给会员拍咖啡新口味短片"
        with (
            patch.dict(os.environ, PREVIEW_MODEL="auto"),
            patch.object(p, "enabled_models", return_value=["semantic"]),
            patch(
                "model_gateway.routes",
                return_value={"semantic": [dict(model="bge-small-zh-v1.5")]},
            ),
            patch("model_gateway.generate", side_effect=infer) as model,
        ):
            self.login(project="cafe-summer")
            self.assertEqual(
                self.post("plan", text=text, token="changed-001").status_code, 409
            )
            model.assert_not_called()
            self.login("lead", "cafe-summer")
            self.assertEqual(
                publish(changed["expected"], base["templates"])["revision"], 2
            )
            self.login(project="cafe-summer")
            response = self.post("plan", text=text, token="restored-001")
            self.assertEqual(response.status_code, 200, response.text)
            self.assertEqual(response.json()["plan"]["template_revision"], 2)
            self.login("lead", "cafe-summer")
            trace = self.get("catalog/traces/" + response.json()["id"]).json()
            self.assertEqual(trace["credit"]["units"], 1)
            self.assertEqual(trace["usage"][0]["gate"]["result"], "accept")

    def test_knowledge_scope(self):
        self.login(project="cafe-summer")
        launch = self.plan()["id"]
        self.assertEqual(self.get("catalog/knowledge").status_code, 403)
        self.login("lead", "cafe-summer")
        edit = dict(
            document="guide",
            expected=0,
            action="publish",
            text="咖啡冲泡培训｜温度＝低温",
        )
        preview = "catalog/knowledge/preview"
        apply = "catalog/knowledge/apply"
        self.assertEqual(
            self.post(preview, **dict(edit, document="hidden")).status_code, 403
        )
        first = self.post(preview, **edit).json()
        self.assertEqual(first["count"], 0)
        self.login(project="cafe-summer")
        training = self.post(
            "plan", text="制作咖啡培训短片", token="training-001"
        ).json()["id"]
        self.login("lead", "cafe-summer")
        self.assertEqual(
            self.post(apply, confirmation=first["confirmation"], **edit).status_code,
            409,
        )
        changed = self.post(preview, **edit).json()
        self.assertEqual(changed["tasks"], [training])
        self.assertEqual(
            self.post(apply, confirmation=changed["confirmation"], **edit).status_code,
            200,
        )
        self.assertEqual(self.post(preview, **edit).status_code, 409)
        conflict = self.post(
            preview, **dict(edit, document="menu", text="午后咖啡系列｜温度＝高温")
        )
        self.assertIn("冲突", conflict.text)
        self.login(project="cafe-summer")
        self.assertEqual(self.get(launch).status_code, 200)
        self.assertEqual(self.get(training).status_code, 409)

    def test_withdraw_and_expiry(self):
        import project_knowledge

        key = self.plan()["id"]
        self.post(key + "/queue")
        self.login("lead")
        change = dict(document="manual", expected=0, action="withdraw")
        x = self.post("catalog/knowledge/preview", **change).json()
        self.assertEqual(x["tasks"], [key])
        self.assertEqual(
            self.post(
                "catalog/knowledge/apply", confirmation=x["confirmation"], **change
            ).status_code,
            200,
        )
        self.assertEqual(self.get("catalog/knowledge").json()[0]["state"], "withdrawn")
        self.assertEqual(
            self.post(
                "catalog/knowledge/preview",
                **dict(change, expected=1, action="publish", text="新版本"),
            ).status_code,
            409,
        )
        self.login("amy")
        self.assertEqual(self.get("reviews/open").json(), [])
        self.assertEqual(self.vote(key).status_code, 409)
        with patch("project_knowledge.time.time", return_value=100):
            self.assertEqual(project_knowledge.state(dict(expires=100)), "expired")
            self.assertEqual(project_knowledge.state(dict(expires=101)), "active")

    def test_followup_outcomes(self):
        self.login(project="cafe-summer")
        text = "咖啡短片讲给新来的吧台同事看"

        def simulate(alias, prompt, choices, rows):
            rows.append(
                dict(
                    model="bge-small-zh-v1.5",
                    alias=alias,
                    input=8,
                    output=1,
                    decision_gap=0.08,
                )
            )
            return "launch"

        with (
            patch.dict(os.environ, PREVIEW_MODEL="semantic"),
            patch("model_gateway.generate", side_effect=simulate),
        ):
            a, b, c = [
                self.post("plan", text=text, token=f"test-case-{i}").json()["detail"][
                    "request_id"
                ]
                for i in range(3)
            ]
        self.assertEqual(self.get("catalog/followups").status_code, 403)
        path = f"clarifications/{b}/abandon"
        self.assertEqual(self.post(path).status_code, 200)
        self.assertEqual(self.post(path).status_code, 409)
        self.assertEqual(
            self.post(
                "plan", text="制作咖啡培训短片", token="bad-0011", retry_of=a
            ).status_code,
            409,
        )
        job = self.post(
            "plan", text=text + "，用途为培训", token="retry-012", retry_of=a
        ).json()["id"]
        self.assertEqual(self.post(f"clarifications/{a}/abandon").status_code, 409)
        self.post(job + "/queue")
        self.assertTrue(p.once())
        self.login("lead", "cafe-summer")
        data = self.get("catalog/followups").json()
        self.assertEqual(
            [
                data[k]
                for k in (
                    "total",
                    "answered",
                    "abandoned",
                    "waiting",
                    "delivered",
                    "corrected",
                    "correction_rate",
                )
            ],
            [3, 1, 1, 1, 1, 1, 100],
        )
        self.assertEqual(self.get("catalog/traces/" + a).json()["child"], job)
        self.assertNotIn(text, json.dumps(data, ensure_ascii=False))
        self.assertEqual(data["replay"][0]["wrong"], 1)
        self.assertEqual(data["replay"][1]["ask"], 1)

    def test_frozen_strategy_results(self):
        import verify_project_strategies

        self.assertEqual(
            verify_project_strategies.run(),
            json.loads(Path("experiments/preview15/strategies.json").read_text()),
        )

    def test_trial_report_and_rollback(self):
        path = "catalog/trial"
        self.login("lead")
        self.assertEqual(self.post(path, expected=0, percent=5).status_code, 409)
        self.login(project="cafe-summer")
        self.assertEqual(self.get(path).status_code, 403)
        self.assertEqual(self.post(path, expected=0, percent=10).status_code, 403)
        self.login("lead", "cafe-summer")
        self.assertEqual(self.post(path, expected=0, percent=100).status_code, 422)
        self.assertEqual(self.post(path, expected=0, percent=10).json()["seq"], 1)
        self.assertEqual(self.post(path, expected=0, percent=0).status_code, 409)

        def simulate(alias, prompt, choices, rows):
            rows.append(
                dict(
                    model="bge-small-zh-v1.5",
                    alias=alias,
                    input=8,
                    output=1,
                    decision_gap=0.01,
                )
            )
            return "launch"

        self.login(project="cafe-summer")
        text = "咖啡短片用于吸引到店消费"
        with (
            patch.dict(os.environ, PREVIEW_MODEL="semantic"),
            patch("model_gateway.generate", side_effect=simulate),
            patch(
                "project_trial.allocation",
                side_effect=[
                    dict(seq=1, arm=a)
                    for a in ("control", "candidate", "candidate", "candidate")
                ],
            ),
        ):
            self.assertEqual(
                self.post("plan", text=text, token="control-001").status_code, 422
            )
            self.assertEqual(
                self.post(
                    "plan", text="给同事拍条咖啡视频复习清洁顺序", token="opposite-01"
                ).status_code,
                422,
            )
            self.assertEqual(
                self.post(
                    "plan", text="咖啡短片邀请顾客来吧台试饮", token="mixed-001"
                ).status_code,
                422,
            )
            job = self.post("plan", text=text, token="candidate-01").json()
        self.assertEqual(
            job["plan"]["routing"]["usage"][0]["gate"]["result"], "trial_accept"
        )
        self.post(job["id"] + "/queue")
        self.assertTrue(p.once())
        self.assertEqual(
            self.post(
                job["id"] + "/feedback", category="source", note="核对出处"
            ).status_code,
            200,
        )
        self.login("lead", "cafe-summer")
        d = self.get(path).json()
        self.assertEqual(
            (d["percent"], d["reason"], d["rework"], d["done"]), (0, "source", 1, 1)
        )
        self.assertEqual(
            d["arms"]["candidate"], dict(total=3, asked=2, relaxed=1, done=1, issues=1)
        )
        self.assertEqual(d["arms"]["control"]["asked"], 1)
        params = dict(before=60, after=15, wage=100, redo=6, equipment=5)
        self.assertEqual(self.post("catalog/estimate", **params).status_code, 422)
        result = self.post("catalog/estimate", unpriced=2, **params).json()
        self.assertEqual((result["net"], result["roi"]), ("58.00", "138.1"))
        self.assertEqual(
            self.post(path, expected=2, percent=5).json()["arms"]["candidate"]["total"],
            0,
        )
        self.assertEqual(self.post(path, expected=3, percent=0).json()["percent"], 0)

    def test_trial_buckets_and_stale_request(self):
        import project_trial, sqlite3, project_store

        db = sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.row_factory = sqlite3.Row
        db.executescript(project_store.DDL)
        self.assertIsNone(project_trial.allocation(db, "b", "00000000"))
        project_trial.change(
            db, "b", "lead", project_trial.Switch(expected=0, percent=5)
        )
        self.assertEqual(
            sum(
                project_trial.allocation(db, "b", f"{i:08x}")["arm"] == "candidate"
                for i in range(100)
            ),
            5,
        )
        project_trial.change(
            db, "b", "lead", project_trial.Switch(expected=1, percent=0)
        )
        with self.assertRaises(p.HTTPException):
            project_trial.verify(
                db, "b", dict(result="trial_accept", trial=dict(seq=1))
            )

    def test_return_costs(self):
        import project_trial as t

        d = dict(done=1, rework=0, priced="0", unknown=0)
        params = t.Inputs(before=0, after=0, wage=60, redo=0, equipment=0)
        self.assertIsNone(t.calculate(d, params)["roi"])
        self.assertEqual(t.calculate(dict(d, priced="1.25"), params)["net"], "-1.25")

    def test_trial_knowledge_conflicts_and_expiration(self):
        import time

        self.login("lead", "cafe-summer")
        edit = dict(
            document="menu",
            expected=0,
            action="publish",
            text="午后咖啡系列｜器具不用洗",
        )
        self.assertIn("可能相反", self.post("catalog/knowledge/preview", **edit).text)
        self.assertEqual(
            self.post(
                "catalog/knowledge/preview", **dict(edit, document="hidden")
            ).status_code,
            403,
        )
        edit.update(text="午后咖啡系列｜节日手冲咖啡", expires=time.time() + 600)
        sig = self.post("catalog/knowledge/preview", **edit).json()["confirmation"]
        self.assertEqual(
            self.post("catalog/knowledge/apply", **edit, confirmation=sig).status_code,
            200,
        )
        self.login(project="cafe-summer")
        job = self.plan()
        self.assertIn("节日手冲咖啡", job["plan"]["lines"])
        with patch("project_knowledge.time.time", return_value=edit["expires"]):
            self.assertEqual(self.get(job["id"]).status_code, 409)
            self.assertEqual(self.post(job["id"] + "/queue").status_code, 409)
            self.assertNotEqual(
                self.post(
                    "plan", text="制作咖啡上新短片", token="expired-001"
                ).status_code,
                200,
            )

    def test_trial_replay(self):
        import verify_project_trial

        self.assertEqual(
            verify_project_trial.run(),
            json.loads(Path("experiments/preview16/results.json").read_text()),
        )
        self.login(project="cafe-summer")
        with patch("model_gateway.generate") as model:
            self.assertEqual(
                self.post(
                    "plan", text="咖啡短片只写会员积分兑换比例", token="unknown-001"
                ).status_code,
                422,
            )
            model.assert_not_called()

    def test_claim_contrast_pairs(self):
        import csv, project_scope

        with open("experiments/preview16/claims.tsv") as f:
            rows = list(csv.DictReader(f, delimiter="\t"))
        with open("business/project_claims.tsv") as f:
            self.assertEqual(
                [list(r.values())[:3] for r in rows],
                list(csv.reader(f, delimiter="\t")),
            )
        counts = {"compatible": 0, "conflict": 0}
        for row in rows:
            try:
                project_scope.check_sources(
                    "cafe-summer", [dict(quote=row[k]) for k in ("source", "revision")]
                )
            except p.HTTPException as exc:
                self.assertEqual(exc.status_code, 409)
                counts[row["expected"]] += 1
        self.assertEqual(counts, {"conflict": 4, "compatible": 0})

    def test_procedure_check(self):
        import csv, project_acceptance

        with open("business/project_claims.tsv") as f:
            for expected, a, b in csv.reader(f, delimiter="\t"):
                refs = [dict(id="one", quote=a), dict(id="two", quote=b)]
                if expected == "conflict":
                    with self.assertRaises(p.HTTPException):
                        project_acceptance.procedures("cafe-summer", refs)
                else:
                    project_acceptance.procedures("cafe-summer", refs)
                project_acceptance.procedures("clock-store", refs)
        self.login("lead", "cafe-summer")
        response = self.post(
            "catalog/knowledge/preview",
            document="menu",
            expected=0,
            action="publish",
            text="午后咖啡系列｜不需要冲洗",
        )
        self.assertEqual(response.status_code, 409)
        self.assertIn("操作要求", response.text)

    def test_delivery_checks(self):
        task = self.plan()
        self.assertEqual(task["plan"]["evidence"]["verified"], 3)
        self.assertEqual(task["plan"]["check"]["structure"]["flagged"], 0)
        self.post(task["id"] + "/queue")
        self.login("amy")
        self.vote(task["id"])
        with patch("project_acceptance.adapter") as lab:
            lab.return_value.review.return_value = dict(ok=False, sha256="untrusted")
            self.assertTrue(p.once())
            lab.return_value.review.assert_called_once()
        self.login()
        self.assertEqual(self.get(task["id"]).json()["status"], "failed")
        self.assertNotEqual(self.get(task["id"] + "/file/video").status_code, 200)

    def test_review_authorization(self):
        job = self.plan()["id"]
        path = job + "/model-review"
        fields = dict(line=1, claim="不应写入追踪记录的补充文案")
        self.assertEqual(self.post(path, **fields).status_code, 409)
        self.assertEqual(self.get("catalog/model-reviews").status_code, 403)
        self.post(job + "/queue")
        self.login("amy")
        self.vote(job)
        self.assertTrue(p.once())
        self.assertEqual(self.post(path, **fields).status_code, 403)
        self.login()
        self.assertEqual(self.post(path, **dict(fields, line=4)).status_code, 422)
        with patch.dict(os.environ, PREVIEW_CLIP="", PREVIEW_NLI=""):
            self.assertEqual(self.post(path, **fields).json()["state"], "disabled")
        sample = dict(
            state="ready",
            cold=False,
            timings=dict(nli=70, registration=30, captions=400),
            latency_ms=510,
            peak_mib=123,
            cpu_ms=500,
            nli=dict(predicted="contradiction"),
        )
        with patch("project_review.run", return_value=sample):
            self.assertEqual(self.post(path, **fields).json()["state"], "ready")
        self.login("lead")
        result = self.get("catalog/model-reviews").json()
        self.assertEqual(result["total"], 2)
        self.assertEqual(result["conflicts"], 1)
        self.assertEqual(result["warm_p95_ms"], 510)
        self.assertNotIn(fields["claim"], self.get("catalog/traces/" + job).text)
        self.login("lead", "cafe-summer")
        self.assertEqual(self.get("catalog/model-reviews").json()["total"], 0)
        self.login()
        with patch("project_review.run", return_value=sample) as run:
            self.login("lead")
            edit = dict(document="manual", expected=0, action="withdraw")
            sig = self.post("catalog/knowledge/preview", **edit).json()["confirmation"]
            self.post("catalog/knowledge/apply", **edit, confirmation=sig)
            self.login()
            self.assertEqual(self.post(path, **fields).status_code, 409)
            run.assert_not_called()
