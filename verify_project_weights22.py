"""Rehydrate the locally trained layers over the exact frozen BGE base."""

import sys, json, hashlib
from pathlib import Path
from project_scope_eval import cases


def verify(folder, weights, record="experiments/preview22/fit.json"):
    import torch
    from transformers import AutoTokenizer, AutoModel
    from safetensors.torch import load_file

    run = json.loads(Path(record).read_text())
    for file, sha in run["files"].items():
        if hashlib.sha256((Path(folder) / file).read_bytes()).hexdigest() != sha:
            raise ValueError("unexpected base")
    torch.set_num_threads(4)
    tok = AutoTokenizer.from_pretrained(folder, local_files_only=True)
    batch = tok(
        [(r["premise"], r["claim"]) for r in cases()], padding=True, return_tensors="pt"
    )
    for item in run["runs"]:
        seed, depth = item["seed"], item["depth"]
        model = AutoModel.from_pretrained(
            folder, local_files_only=True, attn_implementation="eager"
        ).eval()
        head = torch.nn.Linear(model.config.hidden_size, 3)
        state = load_file(Path(weights) / f"seed{seed}-layers{depth}.safetensors")
        head.load_state_dict({k: state.pop("head." + k) for k in head.state_dict()})
        required = (
            {
                k
                for k in model.state_dict()
                if k.startswith(("encoder.layer.2.", "encoder.layer.3."))
            }
            if depth
            else set()
        )
        if set(state) != required:
            raise ValueError("incomplete overlay")
        model.load_state_dict(state, strict=False)
        with torch.no_grad():
            predictions = [
                run["labels"][i]
                for i in head(model(**batch).last_hidden_state[:, 0]).argmax(1).tolist()
            ]
        if predictions != item["predictions"]:
            raise ValueError(f"mismatch {seed}/{depth}")
        print(seed, depth, len(predictions), "matched on CPU")


if __name__ == "__main__":
    verify(*sys.argv[1:])
