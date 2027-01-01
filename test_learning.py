import json
import unittest
from pathlib import Path

import confirmation
import verify_learning


class Learning(unittest.TestCase):
    def test_release_lifecycle(self):
        fixture = Path(__file__).parent / "experiments/learning/results.json"
        self.assertEqual(verify_learning.run(), json.loads(fixture.read_text()))

    def test_isolated_dictionary(self):
        self.assertNotIn("我没说不修", confirmation.RULES["support"]["negations"])

    def test_historical_change_blocks_release(self):
        import os
        import tempfile
        from unittest.mock import patch

        import governance
        import learning
        import runtime

        with (
            tempfile.TemporaryDirectory() as folder,
            patch.dict(os.environ, AGENT_CONFIRM_INTENT="1"),
        ):
            root = Path(folder)
            for rel in [
                "experiments/challenge/cases.json",
                "experiments/confirmation/unseen.json",
            ]:
                p = root / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes((learning.ROOT / rel).read_bytes())
            history = root / "experiments/challenge/cases.json"
            db = runtime.connect(":memory:")
            self.addCleanup(db.close)
            self.addCleanup(
                governance.identity.reset,
                governance.identity.set(("reviewer", "reviewer")),
            )
            text = "电脑黑屏，我没说不修，还是请报修。"
            db.execute("INSERT INTO jobs(id,body,status) VALUES(1,?,'held')", (text,))
            db.execute("INSERT INTO custody VALUES(1,'owner',1)")
            db.commit()
            info = {
                "revision": 0,
                "words": {},
                "items": [{"job": 1, "phrase": "我没说不修"}],
            }
            with (
                patch.object(learning, "ROOT", root),
                patch.object(learning, "state", return_value=info),
            ):
                before = learning.preview(db, "support", 1)
                self.assertTrue(before["passed"])
                items = json.loads(history.read_text())
                items[0][2] = text
                history.write_text(json.dumps(items))
                changed = learning.preview(db, "support", 1)
                self.assertFalse(changed["passed"])
                self.assertEqual(changed["changes"], [1])
                with self.assertRaises(ValueError):
                    learning.change(db, "support", "approve", 0, 1, before["token"])
                self.assertEqual(learning.active(db, "support"), (0, {}))

    def test_five_known_cases(self):
        folder = Path(__file__).parent / "experiments"
        old = json.loads((folder / "confirmation/paraphrase-results.json").read_text())
        samples = json.loads((folder / "confirmation/paraphrases.json").read_text())
        results = json.loads((folder / "learning/cases.json").read_text())
        self.assertEqual(
            [r["case"] for r in results],
            [i for i, r in enumerate(old, 1) if not r["correct"]],
        )
        for row in results:
            scene, text, _ = samples[row["case"] - 1]
            self.assertEqual((scene, text), (row["scene"], row["source"]))
            if row["status"] == "pending":
                self.assertTrue(row["candidate"])
                self.assertEqual(row["checks"], 139)
            else:
                self.assertEqual(row["status"], "held")
