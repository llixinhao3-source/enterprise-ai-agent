"""Frozen multilingual NLI evaluation, no tuning or online requests."""

import csv, hashlib, json, sys
from pathlib import Path


def cases():
    data = Path("business/project_independent.tsv")
    checksum = Path("experiments/preview19/frozen.sha256").read_text().split()[0]
    if hashlib.sha256(data.read_bytes()).hexdigest() != checksum:
        raise ValueError("dataset changed")
    with data.open() as f:
        return list(csv.reader(f, delimiter="\t"))


def summary(rows):
    stats = {}
    for name in sorted({r["industry"] for r in rows} | {"overall"}):
        pool = [x for x in rows if name == "overall" or x["industry"] == name]
        stats[name] = dict(
            total=len(pool),
            correct=sum(x["expected"] == x["predicted"] for x in pool),
            missed_conflict=sum(
                x["expected"] == "contradiction" and x["predicted"] != "contradiction"
                for x in pool
            ),
            false_support=sum(
                x["expected"] != "entailment" and x["predicted"] == "entailment"
                for x in pool
            ),
        )
    return stats


if __name__ == "__main__":
    sys.path.insert(0, str(Path(sys.argv[1]).resolve() / "enterprise-rag-eval"))
    import multilingual_nli, procedure_nli

    dataset = cases()
    previous = {
        v
        for group in ("eval", "holdout")
        for _, a, b in procedure_nli.heldout(group)
        for v in (a, b)
    }
    previous.update(v for _, a, b in procedure_nli.corpus() for v in (a, b))
    if any(v in previous for _, _, a, b in dataset for v in (a, b)):
        raise ValueError("overlap")
    predict = multilingual_nli.load(sys.argv[2])
    rows = [
        dict(industry=i, expected=t, premise=a, hypothesis=b, **predict(a, b))
        for i, t, a, b in dataset
    ]
    print(
        json.dumps(
            dict(
                model=multilingual_nli.MODEL,
                revision=multilingual_nli.REV,
                summary=summary(rows),
                cases=rows,
            ),
            ensure_ascii=False,
            indent=2,
        )
    )
