"""Inspect only generated artifacts. Fail closed if decoding is unavailable."""

import subprocess

from media_planning import POLICY


def inspect(raw, video):
    rule = POLICY["acceptance"]
    filters = ("fps=2," if video else "") + "scale=64:64,format=gray"
    try:
        out = subprocess.run(
            [
                "ffmpeg",
                "-nostdin",
                "-loglevel",
                "error",
                "-xerror",
                "-protocol_whitelist",
                "pipe",
                "-max_pixels",
                "16777216",
                "-threads",
                "1",
                "-f",
                "matroska" if video else "png_pipe",
                "-i",
                "pipe:0",
                "-an",
                "-vf",
                filters,
                "-frames:v",
                "24" if video else "1",
                "-threads",
                "1",
                "-f",
                "rawvideo",
                "pipe:1",
            ],
            input=raw,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            check=True,
            timeout=10,
        ).stdout
    except (OSError, subprocess.SubprocessError):
        return "无法解码，请核查文件和 FFmpeg"
    if not out or len(out) % 4096 or video and len(out) // 4096 < rule["min_frames"]:
        return "可解码画面不足"
    levels = [sum(out[i : i + 4096]) / 4096 for i in range(0, len(out), 4096)]
    if max(levels) < rule["min_luma"]:
        return "采样画面全部过暗"
    if min(levels) > rule["max_luma"]:
        return "采样画面全部过亮"
    return ""
