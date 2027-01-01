"""Run the pinned multilingual model on a frozen challenge and a simulated approval."""

import csv, hashlib, json, sys
from pathlib import Path


def challenge():
    p = Path("business/project_alert_challenge.tsv")
    if (
        hashlib.sha256(p.read_bytes()).hexdigest()
        != Path("experiments/preview21/frozen.sha256").read_text().split()[0]
    ):
        raise ValueError("challenge changed")
    return list(csv.reader(p.read_text().splitlines(), delimiter="\t"))


if __name__ == "__main__":
    sys.path.insert(0, str(Path(sys.argv[1]).resolve() / "enterprise-rag-eval"))
    import multilingual_nli

    predict = multilingual_nli.load(sys.argv[2])
    rows = [
        dict(domain=d, label=t, premise=a, claim=b, **predict(a, b))
        for d, t, a, b in challenge()
    ]
    print(
        json.dumps(
            dict(revision=multilingual_nli.REV, cases=rows),
            ensure_ascii=False,
            indent=2,
        )
    )
