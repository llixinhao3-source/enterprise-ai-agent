"""Run real linked production against local ComfyUI and Chrome with a synthetic fixture."""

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


def pixels(raw, clip=False):
    # Studio centers the square at (270,430) and starts at 440 * .92 pixels.
    vf = ("crop=404:404:68:228," if clip else "") + "scale=96:96,format=rgb24"
    return subprocess.run(
        [
            "ffmpeg",
            "-loglevel",
            "error",
            "-i",
            "pipe:0",
            "-frames:v",
            "1",
            "-vf",
            vf,
            "-f",
            "rawvideo",
            "pipe:1",
        ],
        input=raw,
        check=True,
        timeout=15,
        capture_output=True,
    ).stdout


def compare(raw, fixed, video):
    frame = pixels(video, True)
    if len(frame) != 96 * 96 * 3:
        raise RuntimeError("Invalid frame")

    def mae(data):
        return round(
            sum(abs(a - b) for a, b in zip(frame, pixels(data), strict=True))
            / len(frame),
            3,
        )

    return {"original": mae(raw), "restored": mae(fixed)}


def verify(tmp):
    raw = (
        Path(__file__).resolve().parent.parent / "jewelry-ai-retouch/sample.png"
    ).read_bytes()
    with (
        patch.dict(
            os.environ,
            TASK_DB=tmp + "/db",
            LOCAL_MODEL="",
            AGENT_RAG="tags",
            PRODUCTION_GOALS="restore,clip",
        ),
        TestClient(app) as c,
    ):
        for k in list(os.environ):
            if k.startswith("WORKFLOW_"):
                del os.environ[k]
        os.environ["WORKFLOW_MEMBERS"] = json.dumps(
            {
                "example.training": {
                    "author": {"submitter": "example-author"},
                    "review": {"reviewer": "example-review"},
                }
            }
        )

        def call(path, data=None, review=False):
            headers = {
                "Authorization": "Bearer example-" + ("review" if review else "author")
            }
            return c.request(
                "GET" if data is None else "POST", path, json=data, headers=headers
            ).raise_for_status()

        call("/jobs", {"scenario": "operations", "text": "周五完成运营复盘请归档"})
        yes = {"approved": True}
        call("/jobs/1/decision", yes, True)
        base = "/jobs/1/production"
        brief = {
            "text": "帮我修复这张商品图，再制作一条新品宣传视频。",
            "digest": hashlib.sha256(raw).hexdigest(),
            "size": len(raw),
        }
        plan = call(base + "/preview", brief).json()
        keys = call(base + "/confirm", {**brief, "revision": plan["revision"]}).json()[
            "ids"
        ]
        first, second = [base + "/" + i for i in keys]
        call(first + "/decision", yes, True)
        call(first + "/submit", {"text": base64.b64encode(raw).decode()})
        import workspace

        token = workspace.scope.set("example.training")
        try:
            with service.database() as db:
                if not production_worker.once(db) or production_worker.once(db):
                    raise RuntimeError("Expected only image execution")
                fixed = call(first + "/output").content
                call(second + "/decision", yes, True)
                source = db.execute(
                    "SELECT source FROM productions WHERE id=?", (keys[1],)
                ).fetchone()[0]
                if source != fixed or source == raw:
                    raise RuntimeError("Wrong image")
                if not production_worker.once(db):
                    raise RuntimeError("Video not queued")
                video = call(second + "/output").content
        finally:
            workspace.scope.reset(token)
        error = compare(raw, fixed, video)
        if error["restored"] >= error["original"]:
            raise RuntimeError("Check video source")
        return {
            "goals": [s["goal"] for s in plan["steps"]],
            "caption": plan["caption"],
            "input_sha256": brief["digest"],
            "image_output_sha256": hashlib.sha256(fixed).hexdigest(),
            "video_input_sha256": hashlib.sha256(source).hexdigest(),
            "frame_rgb_mae": error,
            "video_bytes": len(video),
        }


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        print(json.dumps(verify(tmp), ensure_ascii=False, indent=2))
