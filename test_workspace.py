import json, os, unittest, tempfile
from unittest.mock import patch
from fastapi.testclient import TestClient
import jobqueue as q
from api import app


class Spaces(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        spaces = {
            name: {r: name + "-" + r for r in ["submitter", "reviewer", "admin"]}
            for name in ["a.it", "a.hr", "b.it"]
        }
        env = patch.dict(
            os.environ,
            TASK_DB=t.name + "/local.db",
            WORKFLOW_SPACES=json.dumps(spaces),
            LOCAL_MODEL="",
            AGENT_RAG="tags",
            QUEUE_DSN=os.getenv("TEST_QUEUE_DSN", ""),
        )
        env.start()
        self.addCleanup(env.stop)
        self.c = TestClient(app)
        self.addCleanup(self.c.close)
        self.data = dict(scenario="training", text="课程归档", thread="demo")

    def call(self, url, body=None, r="submitter", space="a.it", code=200):
        res = self.c.request(
            "POST" if body is not None else "GET",
            url,
            json=body,
            headers={"Authorization": "Bearer " + space + "-" + r},
        )
        self.assertEqual(res.status_code, code, res.text)
        return res.json()

    def test_memory(self):
        self.call("/jobs", self.data, code=201)
        for s in ("a.hr", "b.it"):
            self.call("/jobs/1", space=s, code=409)
            self.call("/jobs/1/decision", dict(approved=True), "reviewer", s, 409)
        self.call("/jobs/1/decision", dict(approved=True), "reviewer")
        j = self.call("/jobs", self.data, code=201)
        self.assertEqual(j["context"]["memory"], [dict(job=1, text="课程归档")])
        other = self.call("/jobs", dict(self.data, thread="other"), code=201)
        self.assertEqual(other["context"]["memory"], [])
        self.assertEqual(self.call("/jobs", self.data, space="b.it", code=201)["id"], 1)
        self.assertEqual(self.call("/jobs/1")["status"], "done")

    def test_version(self):
        url = "/versions/training"
        self.call(url, dict(expected=0), code=403)
        self.call(url, dict(expected=0, extra=["report"]), "admin")
        self.call(url, dict(expected=0), "admin", code=409)
        self.call(url, dict(expected=1), "admin")
        self.call("/jobs", dict(self.data, revision=2), code=201)
        self.call(url, dict(expected=2, restore=1), "admin")
        self.assertEqual(self.call(url, space="a.hr"), [])
        self.assertEqual(len(self.call("/jobs/1")["steps"]), 1)
        self.assertEqual(
            len(self.call("/jobs", dict(self.data, revision=3), code=201)["steps"]), 2
        )

    def test_queue(self):
        key = self.call("/queue", self.data, code=202)["id"]
        self.call("/queue/" + key, space="b.it", code=409)
        self.assertTrue(q.once())
        self.assertEqual(self.call("/queue/" + key)["job"], 1)
        with q.transaction() as sql:
            sql("UPDATE proposal_queue SET state='running',lease=0 WHERE id=?", (key,))
        self.assertTrue(q.once())
        self.assertEqual(self.call("/queue/" + key)["job"], 1)
        self.assertEqual(self.call("/overview")["recent"], [[1, "pending"]])
