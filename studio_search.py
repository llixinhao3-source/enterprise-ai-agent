"""Optional, local-only vector shortlist. Do not cache department text."""

import os
import unicodedata
from functools import lru_cache
from threading import Lock

_lock = Lock()
MIN_SCORE = 0.55
MIN_GAP = 0.10


def excluded(text, spec):
    normalized = unicodedata.normalize("NFKC", text)
    return any(
        unicodedata.normalize("NFKC", word) in normalized for word in spec.exclusions
    )


@lru_cache(maxsize=1)
def encoder(path):
    import torch
    from transformers import AutoModel, AutoTokenizer

    return (
        torch,
        AutoTokenizer.from_pretrained(path, local_files_only=True),
        AutoModel.from_pretrained(
            path, local_files_only=True, use_safetensors=True
        ).eval(),
    )


def rank(text, specs):
    with _lock:
        try:
            torch, tok, model = encoder(os.environ["STUDIO_BGE_DIR"])
            docs = [
                " ".join(
                    [
                        s.title,
                        *s.aliases,
                        *s.terms,
                        *s.phrases,
                        *(f.name for f in s.fields),
                    ]
                )
                for s in specs
            ]
            batch = tok(
                ["为这个句子生成表示以用于检索相关文章：" + text, *docs],
                truncation=True,
                max_length=512,
                padding=True,
                return_tensors="pt",
            )
            with torch.inference_mode():
                vectors = torch.nn.functional.normalize(
                    model(**batch).last_hidden_state[:, 0], dim=1
                )
                scores = (vectors[1:] @ vectors[0]).tolist()
            return sorted(enumerate(scores), key=lambda p: -p[1]), int(
                batch.attention_mask.sum()
            )
        except (ImportError, OSError, RuntimeError, ValueError, KeyError) as exc:
            raise ValueError("本地语义检索不可用，请手动选择业务") from exc


def shortlist(ranked):
    if (
        not ranked
        or ranked[0][1] < MIN_SCORE
        or (len(ranked) > 1 and ranked[0][1] - ranked[1][1] < MIN_GAP)
    ):
        return []
    return [i for i, _ in ranked[:2]]


def prompt(text, specs, alias):
    return {
        "model": alias,
        "text": text,
        "studio_route": {
            str(i): {
                "业务": s.title,
                "字段": [f.name for f in s.fields],
                "别名": s.aliases,
                "术语": s.terms,
                "问法": s.phrases,
            }
            for i, s in enumerate(specs, 1)
        },
    }
