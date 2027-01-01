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
        peer.close()
        self.assertEqual(self.req().json()["departments"][1]["months"][1]["total"], 0)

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
