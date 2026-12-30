"""Exercise API -> stdio MCP -> text and optional Docker checks, using synthetic files."""

import hashlib
import json
import os
import sys
import tempfile
from pathlib import Path

from verify_execution import server


def verify(tmp):
    env = {
        k: v
        for k, v in os.environ.items()
        if k in {"PATH", "HOME", "LANG", "SYSTEMROOT", "TMPDIR"}
    }
    env.update(TASK_DB=str(Path(tmp) / "tasks.db"), LOCAL_MODEL="", AGENT_RAG="tags")
    with server(env) as client:
        tools = client.get("/file-tools?discover=true").raise_for_status().json()
        assert len(tools) == 4 and all(t["detected"] for t in tools)
        for t in tools:
            client.put(
                "/file-tools/" + t["name"],
                json={"expected": 0, "allowed": ["training", "operations"]},
            ).raise_for_status()
        results = {}
        for scene in ("training", "operations"):
            job = (
                client.post(
                    "/jobs", json={"scenario": scene, "text": "周五完成培训记录"}
                )
                .raise_for_status()
                .json()
            )
            path = "/jobs/" + str(job["id"])
            client.post(path + "/decision", json={"approved": True}).raise_for_status()
            for name, data in [
                ("text_metrics", "周五\n已完成"),
                ("csv_quality", "id,status\n1,\n2,ok"),
            ]:
                raw = data.encode()
                item = (
                    client.post(
                        path + "/files",
                        json={
                            "name": name,
                            "digest": hashlib.sha256(raw).hexdigest(),
                            "size": len(raw),
                        },
                    )
                    .raise_for_status()
                    .json()
                )
                url = path + "/files/" + item["id"]
                assert client.post(url + "/run", json={"text": data}).status_code == 409
                client.post(
                    url + "/decision", json={"approved": True}
                ).raise_for_status()
                assert (
                    client.post(url + "/run", json={"text": data + "!"}).status_code
                    == 409
                )
                result = client.post(url + "/run", json={"text": data})
                record = client.get(path).raise_for_status().json()["file_checks"][0]
                assert client.post(url + "/run", json={"text": data}).status_code == 409
                if (
                    name == "csv_quality"
                    and result.status_code == 409
                    and "--require-docker" not in sys.argv
                ):
                    assert record["state"] == "failed" and record["output"] is None
                    results[scene + "/" + name] = "blocked; no output"
                else:
                    output = result.raise_for_status().json()
                    assert output == (
                        {"characters": 5, "lines": 2, "bytes": 16}
                        if name == "text_metrics"
                        else {"columns": 2, "rows": 2, "empty_cells": 1}
                    )
                    assert record["output"] == output and record["state"] == "done"
                    results[scene + "/" + name] = output
        return {
            "detected": len(tools),
            "results": results,
            "before_approval_http": 409,
            "changed_file_http": 409,
            "replay_http": 409,
        }


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    with tempfile.TemporaryDirectory() as tmp:
        print(json.dumps(verify(tmp), indent=2))
