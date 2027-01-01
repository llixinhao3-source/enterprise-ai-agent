"""Integrated API and lazy local inference pool. Configure identities externally."""

import os
from pathlib import Path
from fastapi import Response
from api import app
from project_pool import pool


@app.get("/health/live")
def live():
    return {"live": True}


@app.get("/health/config")
def configuration(response: Response):
    labs = Path(os.environ["PREVIEW_LABS"])
    required = [
        labs / "enterprise-rag-eval/multilingual_nli.py",
        labs / "ai-video-studio/caption_review.py",
        labs / "jewelry-ai-retouch/registration.py",
        Path(os.environ["PREVIEW_IMAGE"]),
    ]
    configured = all(p.is_file() for p in required) and all(
        os.getenv(k) and (Path(os.environ[k]) / name).is_file()
        for k, name in [
            ("PREVIEW_NLI", "model_quantized.onnx"),
            ("PREVIEW_NLI", "tokenizer.json"),
            ("PREVIEW_CLIP", "model.safetensors"),
        ]
    )
    if not configured:
        response.status_code = 503
    return dict(configured=configured, workers=pool.snapshot()["workers"])
