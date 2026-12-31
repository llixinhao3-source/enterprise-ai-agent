import json
import os
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

import delivery_queue
import service
import workspace
from api import app


class ToolCenter(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        members = {
            "org.ops": {
                "alice": {"submitter": "a", "reviewer": "ar"},
                "bob": {"reviewer": "b"},
                "cai": {"reviewer": "c"},
                "boss": {"admin": "d"},
            },
            "org.hr": {"other": {"admin": "h"}},
        }
        self.enterContext(patch.dict(
            os.environ, TASK_DB=tmp + "/jobs", WORKFLOW_MEMBERS=json.dumps(members),
            LOCAL_MODEL="", AGENT_RAG="tags"
        ))
        self.client = self.enterContext(TestClient(app))
        self.policy = dict(expected=0, allowed=None, daily_limit=2,
                           submitters=["alice"], reviewers=["bob"], timeout_ms=5000)

    def req(self, key="d", path="/tool-center", body=None, code=200):
        method = "GET" if body is None else "PUT" if path.startswith("/tool") else "POST"
        r = self.client.request(method, path, headers={"Authorization":"Bearer "+key}, json=body)
        self.assertEqual(r.status_code, code, r.text[:180])
        return r.json()

    def save(self, code=200, **settings):
        return self.req("d", "/tool-center/ticket", self.policy | settings, code)

    def submit(self, **data):
        job = self.req("a", "/jobs", dict(scenario="support", text="电脑故障") | data, 201)
        return "/jobs/" + str(job["id"])

    def test_scope(self):
        self.req("a", code=403)
        self.save(409, reviewers=["boss"])
        self.save(409, submitters=["other"])
        self.save(422, timeout_ms=0)
        self.save()
        self.save(409)
        self.assertEqual(self.req("h")["tools"]["ticket"]["revision"], 0)
        self.req("d", "/tools/ticket/policy", dict(expected=1, allowed=None, daily_limit=9))
        self.assertEqual(self.req()["tools"]["ticket"]["reviewers"], ["bob"])

    def test_votes(self):
        self.save()
        path = self.submit(scenario="logistics", text="运输延误", extra=["ticket"])
        vote = path + "/decision"
        self.req("c", vote, {"approved":True}, 409)
        self.assertEqual(self.req("b", vote, {"approved":True})["status"], "pending")
        self.save(expected=1, reviewers=["cai"])
        self.req("c", vote, {"approved":True}, 409)
        self.save(expected=2, reviewers=["cai","bob"])
        self.assertEqual(self.req("c", vote, {"approved":True})["status"], "done")
        self.assertEqual(self.req()["tools"]["ticket"]["used"], 1)

    def test_revoked_after_dispatch(self):
        self.save()
        path = self.submit()
        p = self.req("a", path+"/handoff", dict(protocol="execution/1", expected=0, target="server"))
        self.req("b", path+"/dispatch", dict(checkpoint=p["checkpoint"], execution_revision=1))
        self.save(expected=1, submitters=[])
        token = workspace.scope.set("org.ops")
        self.addCleanup(workspace.scope.reset, token)
        with service.database() as db:
            self.assertEqual(delivery_queue.execute(db, delivery_queue.claim(db, "runner")), "blocked")
            self.assertEqual(db.execute("SELECT count(*) FROM tickets").fetchone()[0], 0)
        self.assertEqual(self.req()["recent"][0]["action"], "delivery_blocked")

    def test_timeout_rollback(self):
        self.save(timeout_ms=10)
        path = self.submit()
        with patch("tool_gateway.time.monotonic_ns", side_effect=[0,11000000]):
            result = self.req("b", path+"/decision", {"approved":True})
        self.assertEqual(result["status"], "failed")
        report = self.req()
        self.assertIn("ToolTimeout", report["recent"][0]["detail"]["result"])
        self.assertEqual(report["tools"]["ticket"]["used"], 0)
        self.assertEqual(self.req("b", path+"/retry", {})["status"], "done")
