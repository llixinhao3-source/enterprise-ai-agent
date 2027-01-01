"""Replay the production gate, leaving recorded model calls and case labels fixed."""

from pathlib import Path
import hashlib, json, csv, re
import preview_planner


def read(path):
    with path.open() as f:
        return list(csv.DictReader(f, delimiter="\t"))


def run():
    root = Path("experiments/preview16")
    freeze = Path("business/project_unseen.tsv")
    assert (
        hashlib.sha256(freeze.read_bytes()).hexdigest()
        == (root / "frozen.sha256").read_text().split()[0]
    )
    keys = freeze.read_text().splitlines()
    prior = read(Path("experiments/preview15/matrix.tsv"))
    assert not {r["text"] for r in prior} & {line.split("\t")[2] for line in keys}
    assert len(set(keys)) == len(keys) == 24
    p = json.loads(Path("business/preview_project.json").read_text())
    output = {}
    for name in ("before", "after"):
        rows = read(root / (name + ".tsv"))
        assert [
            "\t".join(r[k] for k in ("project", "expected", "text")) for r in rows
        ] == keys
        output[name] = {}
        for alias, model in (
            ("semantic", "bge-small-zh-v1.5"),
            ("planner", "Qwen2.5-0.5B-Instruct"),
        ):
            for arm in ("control", "candidate"):
                stats = dict(correct=0, wrong=0, ask=0, false_accept=0, calls=0)
                for r in rows:
                    pred = r[alias]
                    stats["calls"] += int(r[alias + "_calls"])
                    if r[alias + "_gate"] != "not_applied":
                        assert r["project"] == p["project"]
                        raw = r[alias + "_raw"]
                        row = dict(model=model, decision_gap=float(r[alias + "_gap"]))
                        ask = preview_planner.confidence(
                            dict(p, _trial=dict(arm=arm, seq=1)),
                            re.sub(r"[，。！、,！!\s]", "", r["text"]),
                            raw,
                            [row],
                        )
                        pred = "clarify" if ask else raw
                        if arm == "control":
                            assert pred == r[alias]
                    stats[
                        "correct"
                        if pred == r["expected"]
                        else "ask"
                        if pred == "clarify"
                        else "wrong"
                    ] += 1
                    stats["false_accept"] += (
                        r["expected"] == "clarify" and pred != "clarify"
                    )
                output[name][alias + "_" + arm] = stats
    return output


if __name__ == "__main__":
    print(json.dumps(run(), indent=2))
