"""Exercise a persistent library, then authorized media reads in separate MCP processes."""

import base64
import hashlib
import json
import os
import subprocess
import tempfile
from pathlib import Path

from verify_execution import server


def sample(video):
    args = ["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i"]
    if video:
        args += [
            "testsrc2=size=160x96:rate=8:duration=3",
            "-c:v",
            "libx264",
            "-movflags",
            "frag_keyframe+empty_moov",
            "-f",
            "mp4",
        ]
    else:
        args += [
            "color=black:size=160x96",
            "-threads",
            "1",
            "-frames:v",
            "1",
            "-c:v",
            "png",
            "-f",
            "image2pipe",
        ]
    return subprocess.run(
        [*args, "pipe:1"], check=True, capture_output=True, timeout=15
    ).stdout


def verify(tmp):
    env = {
        k: v
        for k, v in os.environ.items()
        if k in {"PATH", "HOME", "LANG", "SYSTEMROOT", "TMPDIR", "KNOWLEDGE_SEARCH"}
    }
    env.update(TASK_DB=str(Path(tmp) / "db"), LOCAL_MODEL="", AGENT_RAG="tags")
    result = {"search": env.get("KNOWLEDGE_SEARCH") or "terms"}
    route = "/library/training"
    with server(env) as c:
        c.post(
            route + "/sources",
            json={
                "title": "培训通知",
                "body": "岗前培训时间为周三上午\n培训地点为东楼\n负责人是林老师",
                "department": True,
            },
        ).raise_for_status()
        c.post(
            route + "/sources", json={"title": "我的备忘", "body": "领用编号为 A017"}
        ).raise_for_status()
        first = (
            c.post(route + "/ask", json={"question": "岗前培训时间？", "expected": 0})
            .raise_for_status()
            .json()
        )
        assert first["citations"][0]["line"] == 1
    with server(env) as c:
        data = c.get(route).raise_for_status().json()
        assert len(data["history"]) == 1
        second = (
            c.post(
                route + "/ask",
                json={"question": "那地点呢？", "expected": first["history"][0]["id"]},
            )
            .raise_for_status()
            .json()
        )
        assert second["citations"][0]["source"] == first["citations"][0]["source"]
        assert second["citations"][0]["line"] == 2
        result["source_lines_across_restart"] = [1, 2]
        c.delete(route + "/history").raise_for_status()
        note = (
            c.post(route + "/ask", json={"question": "领用编号", "expected": 0})
            .raise_for_status()
            .json()
        )
        assert note["citations"][0]["kind"] == "personal"
        result["memory_after_clear"] = True
        c.post(
            "/jobs", json={"scenario": "training", "text": "培训完成请归档"}
        ).raise_for_status()
        c.post("/jobs/1/decision", json={"approved": True}).raise_for_status()
        for name in ["image_check", "video_check"]:
            raw = sample(name == "video_check")
            c.put(
                "/file-tools/" + name, json={"expected": 0, "allowed": ["training"]}
            ).raise_for_status()
            key = (
                c.post(
                    "/jobs/1/files",
                    json={
                        "name": name,
                        "digest": hashlib.sha256(raw).hexdigest(),
                        "size": len(raw),
                    },
                )
                .raise_for_status()
                .json()["id"]
            )
            path = "/jobs/1/files/" + key
            body = {"text": base64.b64encode(raw).decode()}
            assert c.post(path + "/run", json=body).status_code == 409
            c.post(path + "/decision", json={"approved": True}).raise_for_status()
            assert (
                c.post(
                    path + "/run", json={"text": base64.b64encode(raw + b"!").decode()}
                ).status_code
                == 409
            )
            output = c.post(path + "/run", json=body).raise_for_status().json()
            assert c.post(path + "/run", json=body).status_code == 409
            if name == "video_check":
                assert output["samples"] == 6 and output["change"] > 0
            else:
                assert output["samples"] == output["dark_samples"] == 1
            result[name] = output
        result["rejected_http"] = {
            "before_approval": 409,
            "wrong_bytes": 409,
            "replay": 409,
        }
    return result


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    with tempfile.TemporaryDirectory() as tmp:
        print(json.dumps(verify(tmp), indent=2))
