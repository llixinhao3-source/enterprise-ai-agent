"""Project-specific decisions remain in policy. Only registered stages run."""

import hashlib
import os
import json
import sys
from pathlib import Path


def sharpness(path, expected):
    import io
    import numpy as np
    from PIL import Image

    raw = Path(path).read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError("asset changed")
    with Image.open(io.BytesIO(raw)) as photo:
        if photo.width * photo.height > 12000000 or min(photo.size) < 3:
            raise ValueError("unsupported resolution")
        photo.thumbnail((512, 512))
        x = np.asarray(photo.convert("L"), dtype=np.float32)
    lap = x[:-2, 1:-1] + x[2:, 1:-1] + x[1:-1, :-2] + x[1:-1, 2:] - 4 * x[1:-1, 1:-1]
    return round(float(lap.var()), 2)


def search(space, project, query, documents):
    from rag import Index

    docs = [
        dict(id=d["id"], text=d["text"], url=d["source"])
        for d in documents
        if d["active"] and (d["space"], d["project"]) == (space, project)
    ]
    if not docs or not query.strip():
        return []
    model = "bge-zh" if os.getenv("BGE_DIR") else ""
    idx = Index(":memory:")
    try:
        idx.build(docs, model)
        hits = idx.search(query)
        lexical = {r["id"] for r in hits["bm25"]}
        fusion = {r["id"]: i for i, r in enumerate(hits["fusion"], 1)}
        return [
            dict(
                id=r["id"],
                quote=r["text"],
                source=r["url"],
                digest=hashlib.sha256(r["text"].encode()).hexdigest(),
                engine=model or "local",
                fusion_rank=fusion[r["id"]],
                rank=i,
                score=r["confidence"],
            )
            for i, r in enumerate(hits["rerank"], 1)
            if r["id"] in lexical and r["numbers_match"]
        ][:5]
    finally:
        idx.db.close()


def validate_shots(samples):
    size = 90 * 160
    if len(samples) != 3 * size or any(
        max(frame) - min(frame) < 30
        for frame in (samples[i : i + size] for i in range(0, len(samples), size))
    ):
        raise ValueError("missing or blank shot")


def finish(path, receipt):
    """Apply short fades at the shot boundaries and verify the final stream."""
    import subprocess

    if hashlib.sha256(path.read_bytes()).hexdigest() != receipt["sha256"]:
        raise ValueError("unexpected render")
    target = path.with_name("delivery.mp4")
    filters = ",".join(
        f"fade=t=in:s={n}:n=6:enable='between(n,{n},{n + 6})',"
        f"fade=t=out:s={n + 113}:n=6:enable='between(n,{n + 113},{n + 119})'"
        for n in (0, 120, 240)
    )
    subprocess.run(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-i",
            str(path),
            "-vf",
            filters,
            "-c:v",
            "libx264",
            "-preset",
            "veryfast",
            "-movflags",
            "+faststart",
            "-an",
            str(target),
        ],
        check=True,
        timeout=25,
    )
    info = json.loads(
        subprocess.check_output(
            ["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(target)],
            timeout=5,
        )
    )
    (stream,) = info["streams"]
    if (stream["width"], stream["height"], int(stream["nb_frames"])) != (
        720,
        1280,
        360,
    ) or abs(float(stream["duration"]) - 15) > 0.05:
        raise ValueError("unexpected video format")
    # A valid 360-frame file can still contain blank shots. Decode each midpoint.
    samples = subprocess.check_output(
        [
            "ffmpeg",
            "-nostdin",
            "-v",
            "error",
            "-i",
            str(target),
            "-vf",
            "fps=1/5,scale=90:160,format=gray",
            "-f",
            "rawvideo",
            "-",
        ],
        timeout=12,
    )
    validate_shots(samples)
    target.replace(path)
    receipt.update(
        sha256=hashlib.sha256(path.read_bytes()).hexdigest(), effect="fade", frames=360
    )


if __name__ == "__main__":
    sys.path.insert(0, sys.argv[1])
    print(json.dumps(search(**json.load(sys.stdin))))
