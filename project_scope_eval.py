"""Frozen evaluation by original source, with explicit distractor types."""

import csv, hashlib
from pathlib import Path
from project_bounds22 import violation


def cases(extra=False):
    root = Path(__file__).resolve().parent
    path = root / (
        "business/project_bounds22.tsv" if extra else "business/project_scope22.tsv"
    )
    if (
        hashlib.sha256(path.read_bytes()).hexdigest()
        != (
            root
            / (
                "experiments/preview22/bounds.sha256"
                if extra
                else "experiments/preview22/frozen.sha256"
            )
        )
        .read_text()
        .split()[0]
    ):
        raise ValueError("test corpus changed")
    for domain, topic, premise, *claims in csv.reader(
        path.read_text().splitlines(), delimiter="\t"
    ):
        for kind, label, claim in zip(
            ["支持", "冲突", "范围改变", "信息不足"],
            ["entailment", "contradiction", "neutral", "neutral"],
            claims,
            strict=True,
        ):
            yield dict(
                domain=domain,
                topic=topic,
                premise=premise,
                claim=claim,
                label=label,
                kind=kind,
            )


def tally(rows, flags):
    tp = fp = fn = scope_fp = 0
    for row, flag in zip(rows, flags, strict=True):
        truth = row["label"] == "contradiction"
        tp += truth and flag
        fp += not truth and flag
        fn += truth and not flag
        scope_fp += row["kind"] == "范围改变" and flag
    return dict(
        total=len(rows),
        alerts=tp + fp,
        hits=tp,
        misses=fn,
        false_alarms=fp,
        scope_fp=scope_fp,
    )


def calculate(counts, minutes, wage, miss, extra):
    """Cost in yuan. Extra false alarm cost excludes the review itself."""
    from decimal import Decimal

    values = [Decimal(str(x)) for x in (minutes, wage, miss, extra)]
    if not all(x.is_finite() and 0 <= x <= 1000000 for x in values):
        raise ValueError("cost out of range")
    m, w, l, e = values
    return float(
        round(
            counts["alerts"] * m * w / 60
            + counts["misses"] * l
            + counts["false_alarms"] * e,
            2,
        )
    )


def bounds_report(base, extra):
    rows = base["rows"]
    expected = list(cases(extra))
    if [{k: r[k] for k in expected[0]} for r in rows] != expected:
        raise ValueError("unaligned bounds")
    original = [r["predicted"] == "contradiction" for r in rows]
    flags = [violation(r["premise"], r["claim"]) for r in rows]
    joint = [x or y for x, y in zip(flags, original, strict=True)]
    return dict(
        summary={
            "base": tally(rows, original),
            "rule": tally(rows, flags),
            "bound": tally(rows, joint),
        },
        rows=[
            dict(r, flags=dict(base=original[i], bound=joint[i]))
            for i, r in enumerate(expected)
        ],
    )


def report(base, fit):
    rows = base["rows"]
    expected = list(cases())
    if [{k: r[k] for k in expected[0]} for r in rows] != expected:
        raise ValueError("unaligned rows")
    options = {"base": [r["predicted"] == "contradiction" for r in rows]}
    options["v21"] = [
        flag or r["flag"] for flag, r in zip(options["base"], rows, strict=True)
    ]
    single = []
    if sorted((r["seed"], r["depth"]) for r in fit["runs"]) != [
        (s, d) for s in (22, 23, 24) for d in (0, 2)
    ]:
        raise ValueError("unexpected experiment design")
    for depth, key in [(0, "head"), (2, "tuned")]:
        votes = []
        for run in fit["runs"]:
            if run["depth"] != depth:
                continue
            if not set(run["predictions"]) <= set(fit["labels"]):
                raise ValueError("unexpected prediction")
            flags = [x == "contradiction" for x in run["predictions"]]
            votes.append(flags)
            single.append(dict(seed=run["seed"], model=key, **tally(rows, flags)))
        options[key] = [sum(x) >= 2 for x in zip(*votes, strict=True)]
    options["joint"] = [
        x or y for x, y in zip(options["base"], options["tuned"], strict=True)
    ]
    options["bound"] = [r["flags"]["bound"] for r in bounds_report(base, False)["rows"]]
    summary = {}
    for k, v in options.items():
        counts = tally(rows, v)
        groups = {}
        for topic in sorted({r["topic"] for r in rows}):
            pairs = [
                (r, f) for r, f in zip(rows, v, strict=True) if r["topic"] == topic
            ]
            groups[topic] = tally(*zip(*pairs))
        summary[k] = dict(
            **counts, example_yuan=calculate(counts, 6, 60, 100, 20), topics=groups
        )
    return dict(
        summary=summary,
        single=single,
        rows=[
            dict(r, flags={k: v[i] for k, v in options.items()})
            for i, r in enumerate(expected)
        ],
    )


def embed(template, data):
    import json

    return template.replace(
        "__RESULTS__",
        json.dumps(
            [data["rows"], data["bounds"]["rows"]],
            ensure_ascii=False,
            separators=(",", ":"),
        ).replace("<", "\\u003c"),
    )


if __name__ == "__main__":
    import json

    folder = Path("experiments/preview22")
    data = report(
        *(
            json.loads((folder / (name + ".json")).read_text())
            for name in ("base", "fit")
        )
    )
    data["bounds"] = bounds_report(
        json.loads((folder / "bounds.json").read_text()), True
    )
    (folder / "comparison.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n"
    )
    Path("public-demo/review-cost.html").write_text(
        embed(Path("platform/review-cost.template.html").read_text(), data)
    )
