"""Compare sentence similarity with explicit conflict screening on public pairs."""

import csv, sys
from pathlib import Path


def run(folder):
    import torch
    from transformers import AutoTokenizer, AutoModel

    torch.set_num_threads(3)
    tokenizer = AutoTokenizer.from_pretrained(folder, local_files_only=True)
    model = AutoModel.from_pretrained(
        folder, local_files_only=True, use_safetensors=True
    ).eval()
    with Path("business/project_claims.tsv").open() as f:
        pairs = list(csv.reader(f, delimiter="\t"))
    inputs = tokenizer(
        [text for _, a, b in pairs for text in (a, b)],
        return_tensors="pt",
        padding=True,
    )
    with torch.inference_mode():
        vectors = model(**inputs).last_hidden_state[:, 0]
        scores = torch.nn.functional.cosine_similarity(vectors[::2], vectors[1::2])
    out = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
    out.writerow(["expected", "source", "revision", "cosine"])
    for pair, score in zip(pairs, scores):
        out.writerow([*pair, f"{score.item():.5f}"])


if __name__ == "__main__":
    run(sys.argv[1])
