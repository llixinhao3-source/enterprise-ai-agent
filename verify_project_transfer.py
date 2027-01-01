"""Offline ablation. Never infer support from a reversed pair."""

import csv, hashlib, json, sys
from pathlib import Path
from verify_project_independent import cases, summary


def transfer():
    data = Path("business/project_transfer.tsv")
    if (
        hashlib.sha256(data.read_bytes()).hexdigest()
        != Path("experiments/preview20/frozen.sha256").read_text().split()[0]
    ):
        raise ValueError("changed")
    return list(csv.reader(data.read_text().splitlines(), delimiter="\t"))


def evaluate(dataset, predict):
    rows = []
    for i, t, a, b in dataset:
        f = predict(a, b)["predicted"]
        r = predict(b, a)["predicted"]
        candidate = "contradiction" if f == "neutral" and r == "contradiction" else f
        rows.append(
            dict(
                industry=i,
                expected=t,
                premise=a,
                hypothesis=b,
                forward=f,
                reverse=r,
                predicted=candidate,
            )
        )
    return dict(
        baseline=summary([dict(x, predicted=x["forward"]) for x in rows])["overall"],
        candidate=summary(rows)["overall"],
        cases=rows,
    )


if __name__ == "__main__":
    sys.path.insert(0, str(Path(sys.argv[1]).resolve() / "enterprise-rag-eval"))
    import multilingual_nli

    predict = multilingual_nli.load(sys.argv[2])
    print(
        json.dumps(
            dict(
                revision=multilingual_nli.REV,
                development=evaluate(cases(), predict),
                transfer=evaluate(transfer(), predict),
            ),
            ensure_ascii=False,
            indent=2,
        )
    )
