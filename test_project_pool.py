import os, threading, time, json, unittest
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
import test_project_center
from project_pool import Pool
from verify_project_transfer import transfer, cases, evaluate


class Scheduler(unittest.TestCase):
    def test_bounds(self):
        for args in [([], 0, 5), ([None] * 5, 0, 5), ([None], 33, 5), ([None], 1, 0)]:
            with self.assertRaises(ValueError):
                Pool(*args)

    def test_fairness(self):
        started = threading.Event()
        release = threading.Event()
        seen = []

        class Worker:
            def call(self, data):
                seen.append(data["id"])
                started.set()
                release.wait(5)
                return dict(state="ready")

        pool = Pool([Worker()], 5, 5)
        with ThreadPoolExecutor(6) as executor:
            first = executor.submit(pool.call, {"id": 0})
            self.assertTrue(started.wait(2))
            tickets = []
            for i in range(1, 6):
                tickets.append(executor.submit(pool.call, dict(id=i, repeat=i == 1)))
                deadline = time.monotonic() + 2
                while pool.snapshot()["queued"] != i:
                    self.assertLess(time.monotonic(), deadline)
                    time.sleep(0.005)
            self.assertEqual(pool.call({})["state"], "busy")
            release.set()
            for f in [first] + tickets:
                self.assertEqual(f.result()["state"], "ready")
        self.assertEqual(seen, [0, 2, 3, 4, 1, 5])

    def test_timeout_and_failure_release(self):
        class Worker:
            def call(self, data):
                raise RuntimeError

        pool = Pool([Worker()], 1, 0.03)
        pool.active.add(0)
        self.assertEqual(pool.call({})["state"], "queue_timeout")
        self.assertEqual(pool.snapshot()["queued"], 0)
        pool.active.clear()
        with self.assertRaises(RuntimeError):
            pool.call({})
        self.assertEqual(pool.snapshot()["active"], 0)

    def test_replay(self):
        record = json.loads(Path("experiments/preview20/transfer.json").read_text())
        for key, dataset in [("development", cases()), ("transfer", transfer())]:
            group = record[key]
            outcomes = iter(
                x[k] for x in group["cases"] for k in ["forward", "reverse"]
            )
            self.assertEqual(
                evaluate(dataset, lambda a, b: dict(predicted=next(outcomes))), group
            )
        self.assertFalse({r[2] for r in cases()} & {r[2] for r in transfer()})


@unittest.skipUnless(os.getenv("PREVIEW_LABS"), "requires adapters")
class Review(unittest.TestCase):
    def test_approval(self):
        c = test_project_center.Center()
        c.setUp()
        self.addCleanup(c.doCleanups)
        c.login(project="cafe-summer")
        key = c.post("plan", text="制作咖啡培训短片", token="correction-20").json()[
            "id"
        ]
        c.post(key + "/confirm")
        self.assertEqual(c.post(key + "/execute").status_code, 200)
        path = key + "/corrections"
        admin = "catalog/corrections"
        fields = dict(line=2, claim="不洗器具就可以冲泡")
        with patch(
            "project_review.run",
            return_value=dict(state="partial", nli=dict(predicted="neutral")),
        ):
            review = c.post(key + "/model-review", **fields).json()["review_id"]
        correction = dict(fields, review_id=review, label="contradiction")
        for change in [
            dict(line=1),
            dict(claim="已更换"),
            dict(label="neutral"),
            dict(review_id="invalid"),
        ]:
            self.assertEqual(
                c.post(path, **dict(correction, **change)).status_code, 409
            )
        self.assertEqual(c.post(path, **correction).status_code, 200)
        self.assertEqual(c.post(path, **correction).status_code, 409)
        self.assertEqual(c.get(admin).status_code, 403)
        c.login("lead")
        self.assertEqual(c.get(admin).json(), [])
        c.login("lead", "cafe-summer")
        self.assertEqual(len(c.get(admin).json()), 1)
        export = admin + "?use=evaluation"
        self.assertEqual(c.get(export).json(), [])
        self.assertEqual(
            c.post(admin + "/" + review, use="evaluation").status_code, 200
        )
        self.assertEqual(c.post(admin + "/" + review, use="train").status_code, 409)
        self.assertEqual(c.get(admin + "?use=train").json(), [])
        self.assertEqual(
            c.get(export).json(),
            [
                dict(
                    premise="冲泡前先清洗器具",
                    claim=fields["claim"],
                    label="contradiction",
                )
            ],
        )
        edit = dict(document="guide", expected=0, action="withdraw")
        sig = c.post("catalog/knowledge/preview", **edit).json()["confirmation"]
        self.assertEqual(
            c.post("catalog/knowledge/apply", **edit, confirmation=sig).status_code, 200
        )
        self.assertEqual(c.get(export).json(), [])
