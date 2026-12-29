import io, json, os, tempfile, unittest
from unittest.mock import patch
from fastapi.testclient import TestClient
from api import app
from evidence import price
from runtime import infer
from service import database


class Pipeline(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        env = patch.dict(
            os.environ,
            TASK_DB=temp.name + "/tasks.db",
            LOCAL_MODEL="",
            AGENT_RAG="tags",
        )
        env.start()
        self.addCleanup(env.stop)
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.data = dict(
            scenario="logistics",
            extra=["ticket", "note"],
            branch=dict(contains="破损", yes=["ticket"], no=["note"]),
        )

    def test_paths(self):
        for text, action, ref in [
            ("外箱破损", "ticket", "LG-01"),
            ("运输延误", "note", "LG-02"),
        ]:
            job = self.client.post("/jobs", json=dict(self.data, text=text)).json()
            self.assertEqual(job["context"]["citation"], ref)
            self.assertEqual([s[0] for s in job["steps"]], ["shipment", action])
            self.assertEqual(
                [e[0] for e in job["events"]], ["retriever", "planner", "reviewer"]
            )
            r = self.client.post(
                f"/jobs/{job['id']}/decision", json=dict(approved=True)
            )
            self.assertEqual(r.json()["status"], "done")
        with database() as db:
            self.assertEqual(
                db.execute("SELECT body FROM tickets").fetchall(), [("外箱破损",)]
            )
            self.assertEqual(
                db.execute("SELECT body FROM notes").fetchall(), [("运输延误",)]
            )

    def test_no_evidence_and_negative(self):
        for text in ["电脑坏了", "外箱没有破损，不必登记"]:
            j = self.client.post("/jobs", json=dict(self.data, text=text)).json()
            self.assertEqual(j["status"], "held")
            self.assertEqual(
                self.client.post(
                    f"/jobs/{j['id']}/decision", json=dict(approved=True)
                ).status_code,
                409,
            )

    def test_invalid_branch(self):
        for k, v in [("contains", " "), ("yes", ["note"]), ("no", ["report"])]:
            body = dict(self.data, text="延误", branch={**self.data["branch"], k: v})
            self.assertEqual(self.client.post("/jobs", json=body).status_code, 409)

    def test_model_accounting(self):
        usage = []
        response = dict(
            response='{"decision":"pass"}', prompt_eval_count=100, eval_count=20
        )
        with patch(
            "runtime.urlopen", return_value=io.BytesIO(json.dumps(response).encode())
        ):
            self.assertEqual(infer("fixture", "query", ["pass", "hold"], usage), "pass")
        with patch.dict(os.environ, GEN_INPUT_CNY_PER_M="1", GEN_OUTPUT_CNY_PER_M="2"):
            self.assertEqual(price(usage)[0]["estimated_cny"], "0.00014")
            usage[0]["input"] = None
            self.assertIsNone(price(usage)[0]["estimated_cny"])

    def test_intent_without_side_effects(self):
        for scenario, text in [
            ("support", "电脑正常，不用报修"),
            ("operations", "帮我查一下周一的天气"),
            ("training", "想问一下培训的费用"),
        ]:
            with self.subTest(text=text):
                job = self.client.post(
                    "/jobs", json=dict(scenario=scenario, text=text)
                ).json()
                self.assertEqual(job["status"], "held")
                self.assertTrue(job["context"]["reason"])
                self.assertEqual(job["attempts"], [])
