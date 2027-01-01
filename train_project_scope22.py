"""Controlled CPU/MPS experiment. Never deploy weights from this command."""

import sys, json, hashlib, time, random
from pathlib import Path
from project_scope_eval import cases

LABELS = ["entailment", "contradiction", "neutral"]
ROOT = Path(__file__).resolve().parent


def training(labs):
    sys.path.insert(0, str(Path(labs).resolve() / "enterprise-rag-eval"))
    import procedure_nli

    rows = list(procedure_nli.corpus())

    def read(name):
        return json.loads((ROOT / "business" / (name + ".json")).read_text())

    for r in read("project_anchors") + read("project_alert_baseline")["cases"]:
        rows.append((r["label"], r["premise"], r["claim"]))
    cfg = read("project_limits22")
    for i, (unit, item, action) in enumerate(
        zip(cfg["units"], cfg["items"], cfg["actions"], strict=True)
    ):
        for n in cfg["values"]:
            for bound, rest, allow, other, delta in cfg["forms"]:
                a = f"每次{bound}{action}{n}{unit}{item}"
                rows.extend(
                    zip(
                        LABELS,
                        [a] * 3,
                        [
                            f"每次{action}{item}{rest}{n}{unit}",
                            f"每次{allow}{action}{n + delta}{unit}{item}",
                            f"每次{other}{action}{n + delta}{unit}{cfg['items'][i - 1]}",
                        ],
                        strict=True,
                    )
                )
    return list(dict.fromkeys(rows))


def run(labs, folder, out, device):
    import torch, transformers
    from transformers import AutoModel, AutoTokenizer
    from safetensors.torch import save_file

    torch.set_num_threads(4)
    path = Path(folder)
    out = Path(out)
    out.mkdir(exist_ok=False)
    digests = {
        f: hashlib.sha256((path / f).read_bytes()).hexdigest()
        for f in ("model.safetensors", "tokenizer.json")
    }
    if (
        digests["model.safetensors"]
        != "354763b9b1357bc9c44f62c6be2276321081ed2567773608c0d0785b61d5a026"
    ):
        raise ValueError("unexpected BGE weights")
    tok = AutoTokenizer.from_pretrained(path, local_files_only=True)
    rows = training(labs)
    test = list(cases())
    seen = {v for _, a, b in rows for v in (a, b)}
    assert not any(r[k] in seen for r in test for k in ("premise", "claim"))

    def encode(pairs):
        batch = tok(pairs, padding=True, return_tensors="pt")
        assert batch.input_ids.shape[1] <= 64
        return batch.to(device)

    x = encode([(a, b) for _, a, b in rows])
    y = torch.tensor([LABELS.index(t) for t, _, _ in rows], device=device)
    target = encode([(r["premise"], r["claim"]) for r in test])
    runs = []
    for seed in [22, 23, 24]:
        for depth in [0, 2]:
            start = time.monotonic()
            torch.manual_seed(seed)
            model = (
                AutoModel.from_pretrained(
                    path, local_files_only=True, attn_implementation="eager"
                )
                .to(device)
                .requires_grad_(False)
            )
            model.eval()
            head = torch.nn.Linear(model.config.hidden_size, 3).to(device)
            groups = [dict(params=head.parameters(), lr=0.002)]
            if depth:
                layers = model.encoder.layer[-depth:]
                layers.requires_grad_(True).train()
                groups.append(dict(params=layers.parameters(), lr=5e-5))
            opt = torch.optim.AdamW(groups, weight_decay=0.01)
            params = [p for g in opt.param_groups for p in g["params"]]
            initial = model.encoder.layer[-1].output.dense.weight.detach().clone()

            def cls(batch):
                return model(**batch).last_hidden_state[:, 0]

            fixed = None
            if not depth:
                fixed = torch.cat(
                    [
                        cls({k: v[i : i + 64] for k, v in x.items()})
                        for i in range(0, len(rows), 64)
                    ]
                )
            order = list(range(len(rows)))
            rng = random.Random(seed)
            losses = []
            for epoch in range(4):
                rng.shuffle(order)
                total = 0
                for start_i in range(0, len(order), 48):
                    idx = torch.tensor(order[start_i : start_i + 48], device=device)
                    opt.zero_grad(set_to_none=True)
                    h = (
                        fixed[idx]
                        if fixed is not None
                        else cls({k: v[idx] for k, v in x.items()})
                    )
                    loss = torch.nn.functional.cross_entropy(head(h), y[idx])
                    loss.backward()
                    torch.nn.utils.clip_grad_norm_(params, 1.0)
                    opt.step()
                    total += loss.detach() * len(idx)
                losses.append(round(total.item() / len(rows), 5))
            model.eval()
            with torch.no_grad():
                preds = [LABELS[i] for i in head(cls(target)).argmax(1).tolist()]
                change = (
                    (model.encoder.layer[-1].output.dense.weight - initial)
                    .abs()
                    .max()
                    .item()
                )
            assert (change > 0) == bool(depth)
            state = {
                "head." + k: v.cpu().contiguous() for k, v in head.state_dict().items()
            }
            state.update(
                {
                    k: v.detach().cpu().contiguous()
                    for k, v in model.named_parameters()
                    if v.requires_grad
                }
            )
            save_file(state, str(out / f"seed{seed}-layers{depth}.safetensors"))
            runs.append(
                dict(
                    seed=seed,
                    depth=depth,
                    params=sum(p.numel() for p in params),
                    loss=losses,
                    max_delta=change,
                    seconds=round(time.monotonic() - start, 2),
                    predictions=preds,
                )
            )
            print(seed, depth, losses, file=sys.stderr, flush=True)
    return dict(
        torch=torch.__version__,
        transformers=transformers.__version__,
        device=device,
        files=digests,
        train=len(rows),
        train_sha=hashlib.sha256(json.dumps(rows).encode()).hexdigest(),
        labels=LABELS,
        runs=runs,
    )


if __name__ == "__main__":
    print(json.dumps(run(*sys.argv[1:]), indent=2))
