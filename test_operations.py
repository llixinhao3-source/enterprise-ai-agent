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

    def test_followup_queue_only_includes_manual_leaves(self):
        with self.db as db:
            for job, route in enumerate(["manual", "manual", "manual", "ask", "rules"], 1):
                db.execute("INSERT INTO jobs(id,status) VALUES(?,?)",
                           (job, "done" if job == 5 else "held"))
                db.execute("INSERT INTO context VALUES(?,?)", (job, json.dumps({
                    "routing": {"path": route}, "parent": 1 if job == 5 else None})))
                db.execute("INSERT INTO plans VALUES(?, 'support','[]')", (job,))
            db.executemany("INSERT INTO followups VALUES(?,'secret')", [(1,), (2,)])
        value = self.req()["value"]
        self.assertNotIn("secret", json.dumps(value))
        row = value["department"]
        self.assertEqual((row["total"], row["manual"], row["contacted"]), (5, 3, 2))
        self.assertEqual(value["waiting"], [
            dict(job=2, scene="support", next_role="submitter"),
            dict(job=3, scene="support", next_role="reviewer"),
        ])
        self.assertEqual(self.req("b")["value"]["waiting"], [])

    def test_submission_cost_includes_shadow_but_not_unrelated_calls(self):
        with self.db as db:
            db.executemany("INSERT INTO jobs(id,status) VALUES(?,'done')", [(1,), (2,), (3,)])
            db.executemany("INSERT INTO plans VALUES(?,?,'[]')",
                           [(1, "support"), (2, "support"), (3, "training")])
            db.execute("INSERT INTO planning_calls VALUES(1,?)",
                       (json.dumps(["baseline", "shadow", "denied"]),))
            db.execute("INSERT INTO planning_calls VALUES(2,'[]')")
            for key in ["baseline", "shadow", "unrelated", "denied"]:
                db.execute("INSERT INTO resource_calls(id,period,status,usage) VALUES(?,?,?,?)",
                           (key, "2000-01", "denied" if key == "denied" else "done",
                            json.dumps({"rows": [{"estimated_cny": "0.001"}]})))
        value = self.req()["value"]
        self.assertEqual(value["scenes"][0]["per_job_cny"], "0.001000")
        self.assertEqual(value["department"]["priced"], 2)
        self.assertIsNone(value["department"]["per_job_cny"])
        with self.db as db:
            db.execute("DELETE FROM resource_calls WHERE id='shadow'")
        self.assertIsNone(self.req()["value"]["scenes"][0]["per_job_cny"])

    def test_latest_feedback_is_not_extrapolated(self):
        with self.db as db:
            db.execute("INSERT INTO jobs(id,status) VALUES(1,'done')")
            db.execute("INSERT INTO custody VALUES(1,'sam',1)")
        self.req("s", body=dict(expected=0, resolved=True, manual=8, assisted=13))
        self.assertEqual(self.req()["value"]["department"]["saved"], -5)
        self.req("s", body=dict(expected=1, resolved=False, note="private"))
        current = self.req()["value"]["department"]
        self.assertEqual((current["resolved"], current["feedback"], current["timed"]), (0, 1, 0))

    def test_matched_costs_require_resolved_latest_pair_and_known_price(self):
        with self.db as db:
            for job in range(1, 6):
                db.execute("INSERT INTO jobs(id,status) VALUES(?,'done')", (job,))
                db.execute("INSERT INTO plans VALUES(?, 'support','[]')", (job,))
                db.execute(
                    "INSERT INTO employee_feedback VALUES(?,1,1,-2,'private',0)", (job,)
                )
                db.execute("INSERT INTO paired_time VALUES(?,1,10,12)", (job,))
            db.execute("INSERT INTO employee_feedback VALUES(4,2,1,90,'',0)")
            db.execute("INSERT INTO employee_feedback VALUES(5,2,0,7,'',0)")
            db.execute("INSERT INTO paired_time VALUES(5,2,8,1)")
            db.execute("INSERT INTO planning_calls VALUES(1,'[]')")
            db.execute(
                "INSERT INTO planning_calls VALUES(2,?)",
                (json.dumps(["main", "shadow"]),),
            )
            for key in ["main", "shadow"]:
                db.execute(
                    "INSERT INTO resource_calls(id,period,status,usage) VALUES(?,?,'done',?)",
                    (
                        key,
                        self.period,
                        json.dumps({"rows": [{"estimated_cny": "0.003"}]}),
                    ),
                )
        data = self.req()["value"]
        self.assertEqual(
            data["department"]["matched"],
            dict(
                count=2,
                manual=20,
                assisted=24,
                planning_cny="0.006",
                missing_pair=1,
                missing_price=1,
                unresolved=1,
            ),
        )
        self.assertEqual(data["department"]["matched"], data["scenes"][0]["matched"])
        self.assertNotIn("private", json.dumps(data))
