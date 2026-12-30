import json
import os
import subprocess
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from fastapi.testclient import TestClient

import csv_check
import file_provider
import file_tools
from api import app


class FileTests(unittest.TestCase):
    def setUp(self):
        tmp = self.enterContext(tempfile.TemporaryDirectory())
        self.enterContext(
            patch.dict(
                os.environ, TASK_DB=tmp + "/db", LOCAL_MODEL="", AGENT_RAG="tags"
            )
        )
        for k in list(os.environ):
            if k.startswith("WORKFLOW_"):
                del os.environ[k]
        self.client = self.enterContext(TestClient(app))
        self.text = "合成记录\n周五"
        self.scope = ["operations", "training"]
        self.discovered = {"text_metrics": "demo", "csv_quality": "csv"}
        self.path = "/jobs/1/files"

    def call(self, path, data=None, status=200, method=None, key=""):
        r = self.client.request(
            method or ("GET" if data is None else "POST"),
            path,
            json=data,
            headers={"Authorization": "Bearer " + key},
        )
        self.assertEqual(r.status_code, status, r.text[:240])
        return r.json()

    def ready(self, scenario="operations", submit="", reviewer=""):
        job = self.call(
            "/jobs", {"scenario": scenario, "text": "周五完成培训记录"}, 201, key=submit
        )
        path = "/jobs/" + str(job["id"])
        self.assertEqual(
            self.call(path + "/decision", {"approved": True}, key=reviewer)["status"],
            "done",
        )
        self.path = path + "/files"

    def policy(self, rev=0, scope=None, status=200, key=""):
        return self.call(
            "/file-tools/text_metrics",
            {"expected": rev, "allowed": self.scope if scope is None else scope},
            status,
            "PUT",
            key,
        )

    def request(self, status=200, key=""):
        digest, size = file_tools.digest(self.text)
        data = self.call(
            self.path,
            {"name": "text_metrics", "digest": digest, "size": size},
            status,
            key=key,
        )
        return self.path + "/" + data.get("id", "")

    def approved(self):
        self.ready()
        with patch.object(file_tools, "contact", return_value=self.discovered):
            self.policy()
        path = self.request()
        self.call(path + "/decision", {"approved": True})
        return path + "/run"

    def test_stdio(self):
        items = self.call("/file-tools?discover=true")
        self.assertEqual(
            {x["name"] for x in items if x["detected"]},
            set(self.discovered) | {"image_check", "video_check"},
        )
        self.assertEqual(self.call("/file-tools"), [])
        self.policy()
        for scene in self.scope:
            self.ready(scene)
            path = self.request()
            self.call(path + "/run", {"text": self.text}, 409)
            self.call(path + "/decision", {"approved": True})
            self.call(path + "/run", {"text": "其他内容"}, 409)
            self.assertEqual(
                self.call(path + "/run", {"text": self.text}),
                {"lines": 2, "characters": 6, "bytes": 19},
            )
            self.call(path + "/run", {"text": self.text}, 409)
            result = self.call(self.path.removesuffix("/files"))["file_checks"][0]
            self.assertEqual(result["state"], "done")
            self.assertNotIn("合成记录", str(result))
        self.assertNotIn("合成记录", str(self.call("/audit")))

    def test_roles(self):
        os.environ["WORKFLOW_MEMBERS"] = json.dumps(
            {
                "org.ops": {
                    "alice": {"submitter": "alice", "reviewer": "own"},
                    "bob": {"reviewer": "bob", "submitter": "other"},
                    "admin": {"admin": "admin"},
                }
            }
        )
        self.call("/file-tools?discover=true", status=403, key="alice")
        self.policy(status=403, key="bob")
        self.ready(submit="alice", reviewer="bob")
        self.request(409, key="alice")
        with patch.object(file_tools, "contact", return_value=self.discovered):
            self.policy(key="admin")
        self.request(409, key="other")
        path = self.request(key="alice")
        self.call(path + "/decision", {"approved": True}, 403, key="alice")
        self.call(path + "/decision", {"approved": True}, 409, key="own")
        self.call(path + "/decision", {"approved": False}, key="bob")
        self.call(path + "/run", {"text": self.text}, 409, key="alice")

    def test_revocation(self):
        run = self.approved()
        self.policy(1, [])
        with patch.object(file_tools, "contact") as m:
            self.call(run, {"text": self.text}, 409)
            m.assert_not_called()

    def test_mid_execution_revocation(self):
        run = self.approved()

        def revoke(*_):
            self.policy(1, [])
            return {"lines": 1, "characters": 2, "bytes": 6}

        with patch.object(file_tools, "contact", side_effect=revoke):
            self.call(run, {"text": self.text}, 409)
        item = self.call("/jobs/1")["file_checks"][0]
        self.assertIsNone(item["output"])
        self.assertEqual(item["state"], "failed")

    def test_concurrent(self):
        run = self.approved()
        with (
            patch.object(
                file_tools,
                "contact",
                return_value={"lines": 2, "characters": 6, "bytes": 19},
            ) as m,
            ThreadPoolExecutor(2) as pool,
        ):
            codes = list(
                pool.map(
                    lambda _: (
                        self.client.post(run, json={"text": self.text}).status_code
                    ),
                    range(2),
                )
            )
            self.assertEqual(sorted(codes), [200, 409])
            self.assertEqual(m.call_count, 1)

    def test_expiry_and_size(self):
        run = self.approved()
        with patch.object(file_tools, "time") as clock:
            clock.time.return_value = 1e12
            self.call(run, {"text": self.text}, 409)
        with self.assertRaises(ValueError):
            file_tools.digest("文" * 22000)
        self.call(
            self.path, {"name": "text_metrics", "digest": "f" * 64, "size": 65537}, 422
        )

    def test_unregistered_or_wrong_scope(self):
        self.policy(scope=["logistics"], status=409)
        with patch.object(file_tools, "contact", return_value={}):
            self.policy(status=409)
        with patch.object(file_tools, "contact", return_value=self.discovered):
            self.policy(scope=["training"])
            self.policy(status=409)
        self.ready()
        self.request(409)

    def test_output_validation(self):
        run = self.approved()
        with patch.object(file_tools, "contact", return_value={"text": "forbidden"}):
            self.call(run, {"text": self.text}, 409)
        self.assertIsNone(self.call("/jobs/1")["file_checks"][0]["output"])

    def test_csv(self):
        self.assertEqual(
            csv_check.analyze(b"a,b\n1,\n3,4"),
            {"rows": 2, "columns": 2, "empty_cells": 1},
        )
        for raw in (b"a,a\n1,1", b"a,b\n1", b"a\n" + b"b\n" * 2001):
            with self.assertRaises(ValueError):
                csv_check.analyze(raw)

    def test_docker(self):
        with (
            patch.object(file_provider.shutil, "which", return_value=None),
            patch.object(file_provider.subprocess, "run") as m,
        ):
            with self.assertRaises(ValueError):
                file_provider.csv_quality("a,b")
            m.assert_not_called()
        with (
            patch.object(file_provider.shutil, "which", return_value="docker"),
            patch.object(
                file_provider.subprocess,
                "run",
                side_effect=[subprocess.TimeoutExpired("docker", 8), None],
            ) as m,
        ):
            with self.assertRaises(ValueError):
                file_provider.csv_quality("a,b")
            args = m.call_args_list[0].args[0]
            self.assertTrue(
                {
                    "--network=none",
                    "--read-only",
                    "--cap-drop=ALL",
                    "--memory=128m",
                    "--pids-limit=16",
                    "--pull=never",
                }.issubset(args)
            )
            self.assertEqual(
                m.call_args_list[1].args[0][-1], args[args.index("--name") + 1]
            )
