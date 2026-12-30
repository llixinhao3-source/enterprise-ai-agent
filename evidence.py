"""Scenario-scoped evidence. Optional hybrid ranking uses the sibling RAG project."""

import json
import os
import sys
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).parent
DOCS = json.loads((ROOT / "business/knowledge.json").read_text())


def retrieve(data):
    scenario, text = data["scenario"], data["text"]
    rows = DOCS.get(scenario, [])
    hits = {key: sum(t in text for t in tags) for key, tags, _ in rows}
    docs = [
        {"id": k, "text": v, "url": "business/knowledge.json#" + k} for k, _, v in rows
    ]
    method = os.getenv("AGENT_RAG") or "tags"
    usage = []
    if method == "tags":
        ranked = sorted(docs, key=lambda d: -hits[d["id"]])
    elif method in ("hybrid", "bge-zh") and docs:
        sys.path.insert(0, str(ROOT.parent / "enterprise-rag-eval"))
        import rag

        index = rag.Index(":memory:")
        hook = None
        sizes = []
        try:
            if method == "bge-zh":
                import semantic

                _, model = semantic.load()

                def count(module, args, kwargs):
                    sizes.append(kwargs["input_ids"].numel())

                hook = model.register_forward_pre_hook(count, with_kwargs=True)
            index.build(docs, method if hook else "")
            ranked = index.search(text)["rerank"]
        finally:
            if hook:
                hook.remove()
            index.db.close()
        if sizes:
            usage.append(
                {
                    "kind": "embedding",
                    "model": method,
                    "input": sum(sizes),
                    "output": 0,
                    "calls": len(sizes),
                }
            )
    elif not docs:
        ranked = []
    else:
        raise ValueError("Unknown AGENT_RAG")
    eligible = [d for d in ranked if hits[d["id"]]]
    return {
        "method": method,
        "source": eligible[0] if eligible else None,
        "usage": usage,
    }


def price(rows):
    import model_policy

    models = (
        model_policy.rates() if any(r["kind"] == "generation" for r in rows) else {}
    )
    for row in rows:
        prefix = "EMBED" if row["kind"] == "embedding" else "GEN"
        total = Decimal(0)
        row["estimated_cny"] = None
        for key in ("input", "output"):
            n = row[key]
            if n == 0:
                continue
            if prefix == "GEN" and models:
                rate = models.get(row.get("model"), {}).get(key)
            else:
                rate = os.getenv(prefix + "_" + key.upper() + "_CNY_PER_M")
            if n is None or not rate:
                break
            amount = Decimal(rate)
            if not amount.is_finite() or amount < 0:
                raise ValueError("Invalid price")
            total += amount * n / 1000000
        else:
            row["estimated_cny"] = str(total)
    return rows
