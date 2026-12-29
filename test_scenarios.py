"""A new department reuses the note tool without changing the engine."""

import os
import tempfile
import unittest
from unittest.mock import patch

import service


class ScenarioReuse(unittest.TestCase):
    def test_training(self):
        training = dict(
            title="培训记录",
            goal="归档培训内容",
            example="培训结束，课程资料已归档",
            required=["课程", "培训"],
            tool="note",
        )
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch.dict(
                os.environ, TASK_DB=os.path.join(tmp, "tasks.db"), LOCAL_MODEL=""
            ),
            patch.dict(service.SCENARIOS, training=training),
        ):
            held = service.propose("training", "资料已归档")
            self.assertEqual(service.inspect_job(held)["status"], "held")
            with self.assertRaises(ValueError):
                service.review(held, True)
            job = service.propose("training", training["example"])
            self.assertEqual(service.inspect_job(job)["status"], "pending")
            with service.database() as db:
                self.assertEqual(
                    db.execute("SELECT count(*) FROM notes").fetchone()[0], 0
                )
            self.assertEqual(service.review(job, True)["status"], "done")
            with service.database() as db:
                rows = db.execute("SELECT body FROM notes").fetchall()
                self.assertEqual(rows, [(training["example"],)])
