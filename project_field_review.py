"""On-demand local diagnostic for authorized material. No changes to production."""

import argparse, hashlib, json, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def digest(file):
    with file.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def run(args):
    labs = args.labs.resolve()
    for name in ("enterprise-rag-eval", "jewelry-ai-retouch", "ai-video-studio"):
        sys.path.insert(0, str(labs / name))
    import registration, caption_review, multilingual_nli, project_preview, shot_review
    from PIL import Image
    import cv2 as cv

    demo = args.case is None
    case = args.case or ROOT / "business/field_review.json"
    spec = json.loads(case.read_text())
    out = args.output
    out.mkdir(parents=True, exist_ok=False)
    if demo:
        original = labs / "assets/coffee.png"
        if (
            digest(original)
            != "cc02f8ca188b167c775a7101b5d767d1e71792cf762c33d6fa15a4599b5a8de7"
        ):
            raise ValueError("unexpected example asset")
        image = registration.load(original)
        h, w = image.shape[:2]
        image[h // 2 : h // 2 + 14, w // 2 : w // 2 + 14] = 0
        matrix = cv.getRotationMatrix2D((w / 2, h / 2), 4, 1.03)
        matrix[:, 2] += [7, 4]
        photo = out / "candidate.png"
        Image.fromarray(cv.warpAffine(image, matrix, (w, h))).save(photo)
        video = out / "candidate.mp4"
        project_preview.render(str(photo), digest(photo), spec["lines"], video)
    else:
        original, photo, video = [
            (case.parent / spec[key]).resolve(strict=True)
            for key in ("reference", "candidate", "video")
        ]
    if (
        not isinstance(spec["lines"], list)
        or len(spec["lines"]) != 3
        or not all(isinstance(s, str) and s.strip() for s in spec["lines"])
    ):
        raise ValueError("expected three lines")
    bound = {
        key: digest(path)
        for key, path in (("original", original), ("photo", photo), ("video", video))
    }
    result = dict(
        demo=demo,
        inputs=bound,
        case={k: spec[k] for k in ("title", "premise", "claim", "lines")},
    )
    result["registration"] = registration.check(original, photo)
    result["nli"] = multilingual_nli.load(args.nli)(spec["premise"], spec["claim"])
    result["quality"] = shot_review.review(video)
    result["captions"] = caption_review.load(args.clip)(video, spec["lines"])
    if (
        result["quality"]["sha256"] != bound["video"]
        or result["captions"]["sha256"] != bound["video"]
        or digest(video) != bound["video"]
        or digest(original) != bound["original"]
        or digest(photo) != bound["photo"]
    ):
        raise ValueError("source changed during analysis")
    thumbs = []
    import base64

    for i in (60, 180, 300):
        frame = shot_review.run(
            "ffmpeg",
            "-v",
            "error",
            "-nostdin",
            "-i",
            str(video),
            "-vf",
            f"select=eq(n\\,{i}),scale=270:480",
            "-frames:v",
            "1",
            "-f",
            "image2pipe",
            "-vcodec",
            "mjpeg",
            "-",
        )
        thumbs.append(base64.b64encode(frame).decode())
    patches = []
    reg = result["registration"]
    if reg["regions"]:
        import numpy as np, io

        ref = registration.load(original)
        h, w = ref.shape[:2]
        aligned = cv.warpAffine(
            registration.load(photo), np.array(reg["matrix"]), (w, h)
        )
        x, y, right, bottom = reg["regions"][0]["box"]
        extent = max(40, right - x, bottom - y)
        cx, cy = (x + right) // 2, (y + bottom) // 2
        for source in (ref, aligned):
            buf = io.BytesIO()
            crop = source[
                max(0, cy - extent) : cy + extent, max(0, cx - extent) : cx + extent
            ]
            tile = Image.fromarray(crop)
            tile.thumbnail((256, 256))
            tile.save(buf, format="PNG")
            patches.append(base64.b64encode(buf.getvalue()).decode())
    if (
        digest(video) != bound["video"]
        or digest(original) != bound["original"]
        or digest(photo) != bound["photo"]
    ):
        raise ValueError("video changed during export")
    (out / "report.json").write_text(
        json.dumps(result, ensure_ascii=False, indent=2) + "\n"
    )
    from project_field_html import page

    (out / "report.html").write_text(page(result, thumbs, patches))


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--labs", type=Path, default=ROOT.parent)
    parser.add_argument("--case", type=Path)
    for name in ("nli", "clip", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    run(parser.parse_args())
