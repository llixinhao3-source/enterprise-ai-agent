import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import demo_impact
import runtime
from api import app


class Impact(unittest.TestCase):
    def setUp(self):
        base = self.enterContext(tempfile.TemporaryDirectory()) + "/store"
        self.base = base
        roster = {
            "org.ops": {"lead": {"admin": "key1"}, "member": {"submitter": "key2"}},
            "org.hr": {"owner": {"admin": "key3"}},
            "ext.hr": {"other": {"admin": "key4"}},
        }
        self.enterContext(
            patch.dict(
                os.environ,
                TASK_DB=base,
                WORKFLOW_MEMBERS=json.dumps(roster),
                VALUE_COMPARISONS="{}",
                OPS_COMPARISONS='{"org.ops":{"lead":["org.hr"]}}',
            )
        )
        self.db = runtime.connect(base + ".org.ops.db")
        self.addCleanup(self.db.close)
        self.c = self.enterContext(TestClient(app))

    def req(self, key="key1", period="2026-01"):
        return self.c.get(
            "/operations/impact",
            params={"period": period},
            headers={"Authorization": "Bearer " + key},
        )

    def test_scope(self):
        self.assertEqual(self.req("key2").status_code, 403)
        self.assertEqual(self.req(period="2026-13").status_code, 422)
        self.assertEqual(len(self.req().json()["departments"]), 1)
        os.environ["VALUE_COMPARISONS"] = (
            '{"org.ops":{"lead":["org.hr","ext.hr","org.ops"]}}'
        )
        rows = self.req().json()["departments"]
        self.assertEqual(rows[1], {"department": "org.hr", "unavailable": True})
        self.assertFalse(Path(self.base + ".org.hr.db").exists())
        self.assertEqual(len(rows), 2)
        peer = runtime.connect(self.base + ".org.hr.db")
        peer.execute(
            "INSERT INTO jobs(id,status,created) VALUES(1,'done','2026-01-05')"
        )
        peer.execute(
            "INSERT INTO context VALUES(1,?)",
            (
                json.dumps(
                    {"usage": [{"kind": "generation", "model": "private-model"}]}
                ),
            ),
        )
        peer.commit()
        peer.close()
        peer_data = self.req().json()["departments"][1]["months"][1]
        self.assertEqual(peer_data["total"], 1)
        self.assertIsNone(peer_data["models"])
        self.assertNotIn("private-model", str(peer_data))

    def test_boundary_latest_pair_and_privacy(self):
        with self.db as db:
            for i, stamp in enumerate(
                ["2025-12-31 15:59:59", "2025-12-31 16:00:00", "2026-01-03 00:00:00"], 1
            ):
                db.execute(
                    "INSERT INTO jobs(id,body,status,created) VALUES(?,'hidden-text','done',?)",
                    (i, stamp),
                )
                db.execute("INSERT INTO custody VALUES(?,'member',1)", (i,))
            for v, mins in [(1, 10), (2, 34)]:
                db.execute(
                    "INSERT INTO employee_feedback VALUES(2,?,0,0,'secret-note',0)",
                    (v,),
                )
                db.execute("INSERT INTO paired_time VALUES(2,?,30,?)", (v, mins))
        r = self.req()
        for private in ["hidden-text", "secret-note", "member", "key1"]:
            self.assertNotIn(private, r.text)
        a, b = r.json()["departments"][0]["months"]
        self.assertEqual((a["period"], a["total"]), ("2025-12", 1))
        self.assertEqual(
            (b["total"], b["active"], b["pairs"], b["after"]), (2, 1, 1, 34)
        )

    def test_demo(self):
        self.assertEqual(
            demo_impact.run(),
            json.loads(
                (Path(__file__).parent / "experiments/impact/results.json").read_text()
            ),
        )

    def test_value_evidence(self):
        m = demo_impact.run()["departments"][0]["months"][1]
        self.assertEqual(m["confirmed"], {"pairs": 54, "before": 1296, "after": 648})
        self.assertEqual(
            m["delivery"], {"total": 45, "automatic": 33, "human": 6, "human_done": 5}
        )
        self.assertEqual(sum(r["feedback"] for r in m["models"]), 60)
        self.assertEqual(sum(r["resolved"] for r in m["models"]), 54)

    def test_manual_recovery_and_attribution(self):
        def call(name, cost):
            return {"kind": "generation", "model": name, "estimated_cny": cost}

        with self.db as db:
            for j, calls in enumerate(
                [
                    [call("x", "1"), call("x", "0.2")],
                    [call("x", None)],
                    [call("y", "2"), call("x", "1")],
                ],
                1,
            ):
                db.execute(
                    "INSERT INTO jobs(id,status,created) VALUES(?,'done','2026-01-01')",
                    (j,),
                )
                db.execute(
                    "INSERT INTO context VALUES(?,?)", (j, json.dumps({"usage": calls}))
                )
                db.execute(
                    "INSERT INTO connector_outbox(job,name,state) VALUES(?,'test','done')",
                    (j,),
                )
            for j, role, action in [
                (1, "worker", "connector_attempt"),
                (2, "admin", "dispatch_resumed"),
                (2, "worker", "connector_attempt"),
                (2, "worker", "connector_attempt"),
            ]:
                db.execute(
                    "INSERT INTO audit(role,member,action,job,detail) VALUES(?,'person',?,?,?)",
                    (role, action, j, json.dumps({"state": "done"})),
                )
        m = self.req().json()["departments"][0]["months"][1]
        self.assertEqual(
            m["delivery"], {"total": 3, "automatic": 1, "human": 1, "human_done": 1}
        )
        self.assertEqual(m["excluded"], 1)
        self.assertEqual(
            m["models"],
            [
                {
                    "model": "x",
                    "jobs": 2,
                    "done": 2,
                    "feedback": 0,
                    "resolved": 0,
                    "unknown": 1,
                    "cost": "1.2",
                }
            ],
        )

    def test_priority_change_counts_as_intervention(self):
        with self.db as db:
            db.execute(
                "INSERT INTO jobs(id,status,created) VALUES(1,'done','2026-01-05')"
            )
            db.execute(
                "INSERT INTO connector_outbox(job,name,state) VALUES(1,'calendar','done')"
            )
            for role, event in [
                ("admin", "dispatch_promoted"),
                ("worker", "connector_attempt"),
            ]:
                db.execute(
                    "INSERT INTO audit(role,member,action,job,detail) VALUES(?,'sample',?,1,?)",
                    (role, event, json.dumps({"state": "done"})),
                )
        mix = self.req().json()["departments"][0]["months"][1]["delivery"]
        self.assertEqual(mix, {"total": 1, "automatic": 0, "human": 1, "human_done": 1})

    def test_compose_blank_grants_allow_only_own_department(self):
        os.environ["VALUE_COMPARISONS"] = ""
        response = self.req()
        self.assertEqual(response.status_code, 200, response.text[:120])
        self.assertEqual(
            [row["department"] for row in response.json()["departments"]], ["org.ops"]
        )
        os.environ["VALUE_COMPARISONS"] = "bad"
        self.assertEqual(self.req().status_code, 409)
