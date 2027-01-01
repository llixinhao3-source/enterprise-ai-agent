"""Local ComfyUI draft adapter. Never replace an approved source or delivery."""

import io, json, os, subprocess, tempfile, time, uuid
from pathlib import Path
import httpx
from PIL import Image
import project_pipeline


def graph(kind):
    if kind == "color":
        return {
            "1": {"class_type": "LoadImage", "inputs": {"image": "$image"}},
            "2": {"class_type": "PortfolioColorAdapter", "inputs": {"image": ["1", 0]}},
            "9": {
                "class_type": "SaveImage",
                "inputs": {"images": ["2", 0], "filename_prefix": "draft"},
            },
        }
    if kind == "export":
        return {
            "1": {"class_type": "LoadVideo", "inputs": {"file": "$video"}},
            "9": {
                "class_type": "SaveVideo",
                "inputs": {
                    "video": ["1", 0],
                    "filename_prefix": "draft",
                    "format": "mp4",
                    "codec": "auto",
                },
            },
        }
    if kind == "generate" and os.getenv("PREVIEW_VIDEO_GRAPH"):
        g = json.loads(Path(os.environ["PREVIEW_VIDEO_GRAPH"]).read_text())
        if (
            g["1"]["class_type"] != "LoadImage"
            or g["9"]["class_type"] != "SaveVideo"
            or g["1"]["inputs"]["image"] != "$image"
            or not any("$script" in n["inputs"].values() for n in g.values())
        ):
            raise ValueError("expected an image, script and SaveVideo")
        return g
    raise ValueError("unsupported draft")


def available():
    local = ["cover", "motion"]
    if not os.getenv("PREVIEW_COMFY_PORT"):
        return local
    return (
        local
        + ["color", "export"]
        + (["generate"] if os.getenv("PREVIEW_VIDEO_GRAPH") else [])
    )


def submit(kind, source, lines):
    if kind not in available():
        raise ValueError("disabled")
    if kind in ("cover", "motion"):
        import project_motion

        raw = project_motion.render(source, lines, kind == "cover")
        if kind == "motion":
            validate(kind, source, raw)
        return raw, "neural-background-v1"
    spec = graph(kind)
    video = kind == "export"
    uid = uuid.uuid4().hex
    name = uid + (
        ".mp4" if video else ".png" if source.startswith(b"\x89PNG") else ".jpg"
    )
    port = int(os.environ["PREVIEW_COMFY_PORT"])
    with httpx.Client(
        base_url=f"http://127.0.0.1:{port}", timeout=12, trust_env=False
    ) as client:
        upload = (
            client.post("/upload/image", files={"image": (name, source)})
            .raise_for_status()
            .json()
        )
        if upload["name"] != name:
            raise ValueError("unexpected upload name")
        for node in spec.values():
            for field, value in node["inputs"].items():
                if value in ("$image", "$video"):
                    node["inputs"][field] = name
                if value == "$script":
                    node["inputs"][field] = "\n".join(lines)
        spec["9"]["inputs"]["filename_prefix"] = "preview_" + uid
        job = (
            client.post("/prompt", json={"prompt": spec})
            .raise_for_status()
            .json()["prompt_id"]
        )
        limit = time.monotonic() + 110
        while time.monotonic() < limit:
            row = client.get("/history/" + job).raise_for_status().json().get(job)
            if row:
                break
            time.sleep(0.35)
        else:
            raise TimeoutError("render not finished")
        if row["status"]["status_str"] != "success":
            raise ValueError("render failed")
        output = row["outputs"]["9"]
        (artifact,) = (
            output.get("images") or output.get("videos") or output.get("gifs") or []
        )
        if artifact["type"] != "output" or not artifact["filename"].startswith(
            "preview_" + uid
        ):
            raise ValueError("unexpected artifact")
        raw = (
            client.get(
                "/view",
                params={k: artifact[k] for k in ("filename", "subfolder", "type")},
            )
            .raise_for_status()
            .content
        )
    validate(kind, source, raw)
    return raw, job


def validate(kind, source, raw):
    if not 0 < len(raw) <= 32 * 1024 * 1024:
        raise ValueError("unexpected size")
    if kind == "color":
        with Image.open(io.BytesIO(source)) as a, Image.open(io.BytesIO(raw)) as b:
            if b.format != "PNG" or a.size != b.size:
                raise ValueError("unexpected image format")
            b.verify()
        return
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "clip.mp4"
        path.write_bytes(raw)
        (s,) = json.loads(
            subprocess.check_output(
                ["ffprobe", "-v", "error", "-of", "json", "-show_streams", str(path)],
                timeout=8,
            )
        )["streams"]
        if (
            raw[4:8] != b"ftyp"
            or s["codec_name"] != "h264"
            or (s["width"], s["height"]) != (720, 1280)
            or abs(float(s["duration"]) - 15) > 0.05
            or int(s["nb_frames"]) != 360
        ):
            raise ValueError("invalid video")
        samples = subprocess.check_output(
            [
                "ffmpeg",
                "-nostdin",
                "-v",
                "error",
                "-i",
                str(path),
                "-vf",
                "fps=1/5,scale=90:160,format=gray",
                "-f",
                "rawvideo",
                "-",
            ],
            timeout=15,
        )
        project_pipeline.validate_shots(samples)
