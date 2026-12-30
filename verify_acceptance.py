"""Real decoding on generated fixtures, plus a controlled bad delivery to a linked workflow."""

import base64
import hashlib
import json
import os
import subprocess
import tempfile
from unittest.mock import patch

from fastapi.testclient import TestClient

import media_acceptance
import production_worker
import service
from api import app


def sample(color, video=False):
    cmd = [
        "ffmpeg",
        "-loglevel",
        "error",
        "-f",
        "lavfi",
        "-i",
        f"color=c={color}:s=96x96:r=8:d=2",
        "-threads",
        "1",
    ]
    if video:
        cmd += ["-c:v", "libvpx", "-f", "webm"]
    else:
        cmd += ["-frames:v", "1", "-c:v", "png", "-f", "image2pipe"]
    return subprocess.run(
        [*cmd, "pipe:1"], capture_output=True, check=True, timeout=15
    ).stdout


def verify(tmp):
    report = {}
    for video in (False, True):
        for color in ("black", "white", "gray"):
            reason = media_acceptance.inspect(sample(color, video), video)
            if bool(reason) != (color != "gray"):
                raise RuntimeError("unexpected decision")
            report[("webm_" if video else "png_") + color] = reason or "pass"
    if not media_acceptance.inspect(b"invalid", True):
        raise RuntimeError("invalid bytes accepted")
    raw = sample("gray")
    with (
        patch.dict(
            os.environ,
            TASK_DB=tmp + "/db",
            MEDIA_MODEL="",
            LOCAL_MODEL="",
            AGENT_RAG="tags",
            PRODUCTION_GOALS="restore,clip",
        ),
        TestClient(app) as c,
    ):
        for k in list(os.environ):
            if k.startswith("WORKFLOW_"):
                del os.environ[k]

        def post(path, body):
            return c.post(path, json=body).raise_for_status().json()

        post("/jobs", {"scenario": "training", "text": "培训完成请归档"})
        yes = {"approved": True}
        post("/jobs/1/decision", yes)
        base = "/jobs/1/production"
        brief = {
            "text": "修图后做视频",
            "digest": hashlib.sha256(raw).hexdigest(),
            "size": len(raw),
        }
        rev = post(base + "/preview", brief)["revision"]
        key = post(base + "/confirm", {**brief, "revision": rev})["ids"][0]
        path = base + "/" + key
        post(path + "/decision", yes)
        post(path + "/submit", {"text": base64.b64encode(raw).decode()})
        with (
            service.database() as db,
            patch("production_worker.comfy", return_value=sample("black")),
        ):
            production_worker.once(db)
            if production_worker.once(db):
                raise RuntimeError("unexpected child run")
        states = {item["goal"]: item["state"] for item in c.get(base).json()["items"]}
        if (
            states != {"restore": "rework", "clip": "blocked"}
            or c.get(path + "/output").status_code != 409
        ):
            raise RuntimeError("bad output delivered")
        report["injected_black_png"] = states
    return report


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        print(json.dumps(verify(tmp), ensure_ascii=False, indent=2))
