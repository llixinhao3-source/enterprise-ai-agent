"""Live integration check using only a synthetic public PNG."""

import base64
import hashlib
import json
import os
import subprocess
import tempfile
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

import production_worker
import service
from api import app


def verify():
    raw = (
        Path(__file__).resolve().parent.parent / "jewelry-ai-retouch/sample.png"
    ).read_bytes()
    with (
        tempfile.TemporaryDirectory() as tmp,
        patch.dict(
            os.environ,
            TASK_DB=tmp + "/db",
            LOCAL_MODEL="",
            AGENT_RAG="tags",
            PRODUCTION_GOALS="color,restore,clip",
        ),
        TestClient(app) as c,
    ):
        for k in list(os.environ):
            if k.startswith("WORKFLOW_"):
                del os.environ[k]
        c.post(
            "/jobs", json={"scenario": "training", "text": "培训完成请归档"}
        ).raise_for_status()
        c.post("/jobs/1/decision", json={"approved": True}).raise_for_status()
        base = "/jobs/1/production"
        report = {}
        for goal in ("color", "restore", "clip"):
            r = c.post(
                base,
                json={
                    "goal": goal,
                    "digest": hashlib.sha256(raw).hexdigest(),
                    "size": len(raw),
                    "caption": "新人培训" if goal == "clip" else "",
                },
            )
            path = base + "/" + r.raise_for_status().json()["id"]
            c.post(path + "/decision", json={"approved": True}).raise_for_status()
            c.post(
                path + "/submit", json={"text": base64.b64encode(raw).decode()}
            ).raise_for_status()
            with service.database() as db:
                production_worker.once(db)
            state = c.get(base).json()["items"][0]
            if state["state"] != "done":
                raise RuntimeError(state)
            output = c.get(path + "/output").raise_for_status().content
            if output == raw:
                raise RuntimeError("unchanged")
            info = subprocess.run(
                [
                    "ffprobe",
                    "-v",
                    "error",
                    "-count_frames",
                    "-show_entries",
                    "stream=codec_name,width,height,nb_read_frames",
                    "-of",
                    "json",
                    "pipe:0",
                ],
                input=output,
                capture_output=True,
                check=True,
                timeout=20,
            )
            stream = json.loads(info.stdout)["streams"][0]
            if int(stream["nb_read_frames"]) < (2 if goal == "clip" else 1):
                raise RuntimeError("empty")
            report[goal] = {"engine": state["engine"], "bytes": len(output), **stream}
        report["usage"] = c.get("/production/summary").raise_for_status().json()
        return report


if __name__ == "__main__":
    print(json.dumps(verify(), indent=2))
