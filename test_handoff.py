import os
import sys
import tempfile
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from api import app


class Integration(unittest.IsolatedAsyncioTestCase):
    async def test_handoff(self):
        with tempfile.TemporaryDirectory() as tmp, patch.dict(os.environ, TASK_DB=tmp+"/tasks.db", LOCAL_MODEL=""):
            rest = TestClient(app)
            self.assertEqual(rest.get("/").status_code, 200)
            params = StdioServerParameters(command=sys.executable, args=["bridge.py"],
                                          env={"TASK_DB": os.environ["TASK_DB"]})
            async with stdio_client(params) as streams, ClientSession(*streams) as client:
                await client.initialize()
                names = {t.name for t in (await client.list_tools()).tools}
                self.assertEqual(names, {"submit", "status", "scenarios"})
                result = await client.call_tool("submit", {"scenario":"support","text":"电脑坏了"})
                self.assertFalse(result.isError)
                self.assertEqual(rest.get("/jobs/1").json()["status"], "pending")
                for code in (200, 409):
                    self.assertEqual(rest.post("/jobs/1/decision", json={"approved":True}).status_code, code)
                reply = await client.call_tool("status", {"job":1})
                self.assertIn("done", str(reply.content))
            for text, status in [("周五盘点", "pending"), ("盘点", "held")]:
                row = rest.post("/jobs", json={"scenario":"operations", "text":text}).json()
                self.assertEqual(row["status"],status)
                self.assertEqual(row["action"],"note")
