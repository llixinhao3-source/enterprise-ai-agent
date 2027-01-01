import json
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import connector_gateway as gateway
import test_studio


class Connectors(unittest.TestCase):
    setUp = test_studio.Studio.setUp
    call = test_studio.Studio.call

    def register(self, name, revision=0, enabled=True, status=200):
        return self.call(
            "lead",
            "register",
            {"name": name, "revision": revision, "enabled": enabled},
            status,
        )

    def publish(self, name):
        self.register(name)
        spec = json.loads(Path("business/intent_desk.json").read_text())["templates"][
            "book"
        ]
        if name != "calendar":
            title, example = gateway.CONFIG["examples"][name]
            spec.update(
                title=title,
                policy="只在合成数据或本地服务中验证，不对外发送。",
                aliases=[],
                terms=[],
                phrases=[],
                exclusions=[],
            )
            fields = gateway.CATALOG[name]["fields"] or ["说明"]
            spec["fields"] = [
                {
                    "name": f,
                    "kind": "text",
                    "example": example,
                }
                for f in fields
            ]
        spec.update(key="sample_" + name, connector=name, submitter="sam")
        self.call("lead", "publish", {"revision": 0, "spec": spec})
        return {
            "key": spec["key"],
            "revision": 1,
            "values": {f["name"]: f["example"] for f in spec["fields"]},
        }

    def approve(self, form):
        job = self.call("sam", "submit", form)["job"]
        self.call("amy", "vote", {"job": job, "approved": True})
        return job

    def deliver(self, job, n=0, outage=False, status=200):
        return self.call(
            "lead", "deliver", {"job": job, "expected": n, "outage": outage}, status
        )

    def test_approval_recheck_and_replay(self):
        self.register("unknown", status=409)
        form = self.publish("calendar")
        self.register("calendar", status=409)
        self.call("other", "submit", form, 409)
        job = self.call("sam", "submit", form)["job"]
        self.deliver(job, status=409)
        self.call("amy", "vote", {"job": job, "approved": True})
        self.call("amy", "deliver", {"job": job, "expected": 0}, 403)
        self.call("lead", "deliver", {"job": job, "expected": 0}, 409, space=1)
        self.register("calendar", 1, False)
        self.deliver(job, status=409)
        self.register("calendar", 2)
        self.assertEqual(self.deliver(job, outage=True)["state"], "retry")
        self.deliver(job, status=409)
        with ThreadPoolExecutor(max_workers=2) as pool:
            first, second = list(pool.map(lambda _: self.deliver(job, 1), range(2)))
        self.assertEqual(first, second)
        self.assertEqual(first["state"], "done")
        self.assertEqual(first["attempts"], 2)
        self.assertEqual(self.call("sam")["jobs"][0]["transfer"], first)

    def test_calendar_boundaries(self):
        form = self.publish("calendar")
        self.assertEqual(self.deliver(self.approve(form))["state"], "done")
        form["values"]["时段"] = "14:30-16:00"
        self.assertEqual(self.deliver(self.approve(form))["state"], "blocked")
        form["values"]["时段"] = "15:00-16:00"
        self.assertEqual(self.deliver(self.approve(form))["state"], "done")
        form["values"]["时段"] = "16:00-15:00"
        self.call("sam", "submit", form, 409)

    def test_rejections_and_limit(self):
        form = self.publish("wecom")
        job = self.call("sam", "submit", form)["job"]
        self.call("amy", "vote", {"job": job, "approved": False})
        self.deliver(job, status=409)
        job = self.approve(form)
        for i in range(3):
            row = self.deliver(job, i, True)
        self.assertEqual(row["state"], "failed")
        self.deliver(job, 3, status=409)

    def test_adapters(self):
        for name in gateway.CATALOG:
            if name == "calendar":
                continue
            with self.subTest(name=name):
                form = self.publish(name)
                row = self.deliver(self.approve(form))
                self.assertEqual(row["state"], "done", row)
                data = row["receipt"]
                if name == "database":
                    self.assertGreater(data["tickets"], 0)
                elif name == "comfy":
                    self.assertEqual(
                        data["prompt"]["2"]["inputs"]["text"],
                        gateway.CONFIG["examples"][name][1],
                    )
                elif name == "erp":
                    self.assertEqual(data["data"]["available"], 12)
                elif name == "crm":
                    self.assertEqual(data["data"]["stage"], "需求确认")
                elif name == "mcp":
                    self.assertEqual(data["data"]["name"], "便携投影仪")
                else:
                    self.assertIn(
                        gateway.CONFIG["examples"][name][1], str(data["message"])
                    )
