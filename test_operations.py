import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import budget
import runtime
import operations
from api import app


class Operations(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.base = tmp + "/tasks"
        roster = {
            "a.ops": {"lead": {"admin": "a"}, "sam": {"submitter": "s"}},
            "a.hr": {"lead": {"admin": "b"}},
            "a.new": {"other": {"admin": "c"}},
            "b.ops": {"other": {"admin": "d"}},
        }
        self.enterContext(patch.dict(os.environ, TASK_DB=self.base,
            WORKFLOW_MEMBERS=json.dumps(roster), OPS_COMPARISONS="{}"))
        self.client = self.enterContext(TestClient(app))
        self.db = runtime.connect(self.base + ".a.ops.db")
        self.addCleanup(self.db.close)
        self.period = budget.month()

    def req(self, key="a", code=200, period=None, body=None):
        r = self.client.request("GET" if body is None else "POST",
            "/operations" if body is None else "/jobs/1/outcome",
            headers={"Authorization":"Bearer "+key},
            params={} if period is None else {"period":period}, json=body)
        self.assertEqual(r.status_code, code, r.text[:150])
        return r.json()

    def test_pairs_and_revisions(self):
        with self.db as db:
            db.execute("INSERT INTO jobs(id,body,status) VALUES(1,'private','done')")
            db.execute("INSERT INTO custody VALUES(1,'sam',1)")
        data = dict(expected=0, resolved=True, manual=8, assisted=13)
        self.req("s", 409, body=dict(data, minutes=0))
        self.req("s", 409, body=dict(data, manual=None))
        self.assertEqual(self.req("s", body=data)["minutes"], -5)
        self.assertEqual(self.req()["feedback"]["pairs"], 1)
        self.req("s", 409, body=data)
        self.req("s", body=dict(expected=1, resolved=False, minutes=0, note="private"))
        out = self.req()
        self.assertNotIn("private", json.dumps(out))
        self.assertEqual(out["feedback"], dict(count=1, resolved=0, timed=1, saved=0,
                                               pairs=0, manual=0, assisted=0))

    def test_scope_and_unknown_cost(self):
        self.req("s",403)
        self.req(period="2026-13",code=422)
        with runtime.connect(self.base+".a.hr.db") as db:
            for i, status in enumerate(["done","failed","denied","skipped"]):
                event = {"rows":[{"input":3,"output":2,"estimated_cny":"0.000017"}]} if not i else {}
                db.execute("INSERT INTO resource_calls(id,period,member,status,usage) VALUES(?,?,?,?,?)",
                           (str(i),self.period,"private",status,json.dumps(event)))
        self.assertFalse(self.req()["peers"])
        os.environ["OPS_COMPARISONS"]=json.dumps({"a.ops":{"lead":["a.hr","a.new","b.ops","a.hr"]}})
        rows = self.req()["peers"]
        self.assertEqual(rows, [dict(department="a.hr",calls=2,failed=1,denied=1,tokens=5,
                                     known_cny="0.000017",unknown=1),
                                dict(department="a.new",unavailable=True)])
        self.assertFalse(Path(self.base+".a.new.db").exists())
        self.assertFalse(self.req("b")["peers"])

    def test_calendar_and_retries(self):
        with self.db as db:
            for i, stamp in enumerate(["2025-12-31 15:59:59","2025-12-31 16:00:00"]):
                db.execute("INSERT INTO jobs(id,status,created) VALUES(?,?,?)",(i+1,"done",stamp))
            db.execute("INSERT INTO attempts VALUES(2,1,0,10,1,'ticket / ToolTimeout')")
            db.execute("INSERT INTO attempts VALUES(2,2,1,2,1,'ticket')")
            db.execute("INSERT INTO tool_trace VALUES(2,1,1,'ticket','failed',10)")
            db.execute("INSERT INTO tool_trace VALUES(2,2,1,'ticket','done',2)")
        out=self.req(period="2026-01")
        self.assertEqual((out["total"],out["recovered"],out["failures"]), (1,1,[["ticket / ToolTimeout",1]]))
        self.assertEqual(out["tools"][0]["p95_ms"],10)
        self.assertEqual((out["successes"],out["attempts"]), (1,2))
        self.assertEqual(operations.latency(list(range(1,21)))["p95_ms"],19)
        self.assertIsNone(operations.latency([])["p95_ms"])
