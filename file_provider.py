"""Trusted stdio provider. CSV processing always requires Docker."""

import json
import shutil
import subprocess
import uuid
from pathlib import Path

from mcp.server.fastmcp import FastMCP

import media_probe

server = FastMCP("File checks")
IMAGE = "python:3.12-slim"


def checked(text):
    data = text.encode()
    if not 0 < len(data) <= 65536 or "\0" in text:
        raise ValueError("invalid input")
    return data


@server.tool()
def text_metrics(text: str) -> dict:
    """Count text lines and non-whitespace characters in a trusted local process."""
    data = checked(text)
    return {
        "lines": len(text.splitlines()),
        "characters": sum(not c.isspace() for c in text),
        "bytes": len(data),
    }


def command(binary, name):
    code = Path(__file__).with_name("csv_check.py").read_text()
    return [
        binary,
        "run",
        "--rm",
        "--pull=never",
        "--name",
        name,
        "-i",
        "--network=none",
        "--read-only",
        "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--user=65534:65534",
        "--cpus=0.5",
        "--memory=128m",
        "--memory-swap=128m",
        "--pids-limit=16",
        "--log-driver=none",
        IMAGE,
        "python",
        "-I",
        "-B",
        "-c",
        code,
    ]


@server.tool()
def csv_quality(text: str) -> dict:
    """Check rectangular CSV in a disposable Docker container."""
    data = checked(text)
    binary = shutil.which("docker")
    if not binary:
        raise ValueError("docker unavailable")
    name = "filecheck-" + uuid.uuid4().hex
    try:
        result = subprocess.run(
            command(binary, name),
            input=data,
            capture_output=True,
            timeout=8,
            check=True,
        )
    except subprocess.TimeoutExpired:
        subprocess.run(
            [binary, "rm", "-f", name], timeout=3, capture_output=True, check=False
        )
        raise ValueError("timeout") from None
    if len(result.stdout) > 1024:
        raise ValueError("result too long")
    return json.loads(result.stdout)


@server.tool()
def image_check(text: str) -> dict:
    """Analyze one approved PNG or JPEG."""
    return media_probe.analyze(text, False)


@server.tool()
def video_check(text: str) -> dict:
    """Analyze up to 24 grayscale samples from an approved short video."""
    return media_probe.analyze(text, True)


if __name__ == "__main__":
    server.run(transport="stdio")
