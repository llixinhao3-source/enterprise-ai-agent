"""CPU neural backdrop renderer. Product pixels and captions are separate layers."""

from pathlib import Path
import io, json, math, os, subprocess, tempfile
import numpy as np
from PIL import Image, ImageDraw, ImageFont, ImageOps

WEIGHTS = Path(__file__).with_name("business") / "background.json"


def backgrounds():
    layers = [
        np.array(x, dtype=np.float32) for x in json.loads(WEIGHTS.read_text())["layers"]
    ]
    y, x = np.mgrid[-1:1:128j, -1:1:72j].astype(np.float32)
    for frame in range(360):
        angle = frame * math.tau / 360
        u = np.stack(
            [x, y, np.full_like(x, math.sin(angle)), np.full_like(y, math.cos(angle))],
            -1,
        )
        for w, b in zip(layers[::2], layers[1::2]):
            u = u @ w.T + b
            u = np.tanh(u) if u.shape[-1] > 1 else 1 / (1 + np.exp(-u))
        pixels = np.array([7, 30, 35]) + u * np.array([43, 89, 78])
        yield Image.fromarray(pixels.astype("uint8")).resize(
            (720, 1280), Image.Resampling.BICUBIC
        )


def render(source, lines, still):
    path = next(
        (
            p
            for p in [
                os.getenv("PREVIEW_FONT"),
                "/System/Library/Fonts/STHeiti Medium.ttc",
                "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
            ]
            if p and Path(p).exists()
        ),
        None,
    )
    if not path:
        raise ValueError("Chinese font required")
    white = "#fff7e5"
    gold = "#f1bc74"
    small = ImageFont.truetype(path, 24)
    with Image.open(io.BytesIO(source)) as src:
        photo = ImageOps.contain(src.convert("RGB"), (614, 560))
    layouts = []
    for i, line in enumerate(lines):
        layer = Image.new("RGBA", (720, 1280))
        pen = ImageDraw.Draw(layer)
        pen.text((54, 85), "S T U D I O     /     0" + str(i + 1), white, font=small)
        pen.text((665, 85), "15 SEC", gold, font=small, anchor="ra")
        pen.line((54, 143, 666, 143), fill=white, width=1)
        pen.ellipse((35, 215, 685, 865), outline=gold, width=2)
        layer.paste(photo, ((720 - photo.width) // 2, 540 - photo.height // 2))
        size = min(78, 600 // max(1, len(line)))
        pen.text(
            (360, 966), line, white, font=ImageFont.truetype(path, size), anchor="mm"
        )
        for j in range(3):
            pen.rectangle(
                (54 + j * 206, 1140, 248 + j * 206, 1146), gold if i == j else "#66918c"
            )
        layouts.append(layer)

    def frames():
        for n, page in enumerate(backgrounds()):
            front = layouts[n // 120]
            page.paste(front, (0, 0), front)
            yield page

    if still:
        buf = io.BytesIO()
        next(frames()).save(buf, format="PNG")
        return buf.getvalue()
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "motion.mp4"
        with subprocess.Popen(
            [
                "ffmpeg",
                "-v",
                "error",
                "-f",
                "rawvideo",
                "-pix_fmt",
                "rgb24",
                "-s",
                "720x1280",
                "-r",
                "24",
                "-i",
                "pipe:0",
                "-an",
                "-pix_fmt",
                "yuv420p",
                "-c:v",
                "libx264",
                "-preset",
                "veryfast",
                "-movflags",
                "+faststart",
                str(out),
            ],
            stdin=subprocess.PIPE,
        ) as proc:
            for page in frames():
                proc.stdin.write(page.tobytes())
            proc.stdin.close()
            if proc.wait(timeout=45):
                raise ValueError("render failed")
        return out.read_bytes()
