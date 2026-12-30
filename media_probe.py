"""Decode bounded grayscale samples from an approved byte stream. No filesystem inputs."""

import base64
import shutil
import subprocess

LIMIT = 1048576


def decode(value, video):
    if len(value) > 1398104:
        raise ValueError("media too large")
    raw = base64.b64decode(value, validate=True)
    if not 0 < len(raw) <= LIMIT:
        raise ValueError("invalid size")
    if video and raw[4:8] == b"ftyp":
        fmt = "mov"
    elif video and raw.startswith(b"\x1aE\xdf\xa3"):
        fmt = "matroska"
    elif not video and raw.startswith(b"\x89PNG\r\n\x1a\n"):
        fmt = "png_pipe"
    elif not video and raw.startswith(b"\xff\xd8\xff"):
        fmt = "jpeg_pipe"
    else:
        raise ValueError("unexpected media type")
    return raw, fmt


def analyze(value, video):
    raw, fmt = decode(value, video)
    binary = shutil.which("ffmpeg")
    if not binary:
        raise ValueError("FFmpeg unavailable")
    count = 24 if video else 1
    filters = ("fps=2," if video else "") + "scale=64:64,format=gray"
    cmd = [
        binary,
        "-nostdin",
        "-loglevel",
        "error",
        "-max_alloc",
        "33554432",
        "-protocol_whitelist",
        "pipe",
        "-threads",
        "1",
        "-max_pixels",
        "16777216",
        "-f",
        fmt,
        "-i",
        "pipe:0",
        "-map",
        "0:v:0",
        "-an",
        "-sn",
        "-dn",
        "-vf",
        filters,
        "-frames:v",
        str(count),
        "-threads",
        "1",
        "-f",
        "rawvideo",
        "pipe:1",
    ]
    out = subprocess.run(
        cmd,
        input=raw,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        timeout=8,
        check=True,
    ).stdout
    if not out or len(out) % 4096 or len(out) > count * 4096:
        raise ValueError("decode failed")
    levels = [round(sum(out[i : i + 4096]) / 4096) for i in range(0, len(out), 4096)]
    changes = [
        sum(
            abs(a - b)
            for a, b in zip(out[i - 4096 : i], out[i : i + 4096], strict=True)
        )
        / 4096
        for i in range(4096, len(out), 4096)
    ]
    return {
        "samples": len(levels),
        "brightness": round(sum(levels) / len(levels)),
        "dark_samples": sum(v < 30 for v in levels),
        "change": round(max(changes, default=0)),
    }
