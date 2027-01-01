"""Run from repository root with local BGE and Ollama. Never submits a job."""

import json
import os
import subprocess
from pathlib import Path
from statistics import median
from time import perf_counter

import studio
import studio_search as search
import worker

ROOT = Path("experiments/semantic114")
ALIAS = "bench"


def rules():
    script = """import {route} from './platform/web/intake.mjs'
import {readFileSync} from 'node:fs'
const {cases,catalog}=JSON.parse(readFileSync('experiments/semantic114/cases.json'))
cases.push(...JSON.parse(readFileSync('experiments/semantic114/holdout.json')))
const versions=catalog.map(spec=>({spec}))
console.log(JSON.stringify(cases.map(([,text])=>{
 const start=performance.now()
 const {matches,blocked}=route(text,versions)
 return {key:matches.length===1?matches[0].spec.key:null,stop:blocked||matches.length>0,ms:performance.now()-start}
})))"""
    return json.loads(
        subprocess.check_output(["node", "--input-type=module", "-e", script])
    )


def result(key, ms, embed=0, usage=()):
    return {
        "key": key,
        "ms": round(ms, 4),
        "embed": embed,
        "input": sum(u["input"] for u in usage),
        "output": sum(u["output"] for u in usage),
        "calls": len(usage),
    }


def generate(text, specs):
    start = perf_counter()
    reply = worker.run("selector", search.prompt(text, specs, ALIAS))
    n = int(reply["choice"])
    return result(
        specs[n - 1].key if n else None,
        (perf_counter() - start) * 1000,
        usage=reply["usage"],
    )


def summarize(rows):
    metrics = {}
    for mode in ["rules", "vector", "model", "hybrid"]:
        items = [row[mode] for row in rows]
        metrics[mode] = {
            "correct": sum(r[mode]["key"] == r["expected"] for r in rows),
            "wrong": sum(
                r[mode]["key"] is not None and r[mode]["key"] != r["expected"]
                for r in rows
            ),
            "miss": sum(
                r[mode]["key"] is None and r["expected"] is not None for r in rows
            ),
            "median": round(median(x["ms"] for x in items), 4),
            **{
                k: sum(x[k] for x in items)
                for k in ["calls", "embed", "input", "output"]
            },
        }
    return metrics


def main():
    os.environ["MODEL_ROUTES"] = (
        '{"bench":[{"protocol":"ollama","model":"qwen2.5:3b"}]}'
    )
    data = json.loads((ROOT / "cases.json").read_text())
    data["cases"].extend(json.loads((ROOT / "holdout.json").read_text()))
    specs = [
        studio.Spec(
            **s,
            policy="合成示例",
            tool="ticket",
            approvals=1,
            risk="normal",
            model="",
            submitter="",
        )
        for s in data["catalog"]
    ]
    search.rank("预热", specs)
    generate("预热", specs)
    rows = []
    for (kind, text, expected), rule in zip(data["cases"], rules(), strict=True):
        start = perf_counter()
        ranking, tokens = search.rank(text, specs)
        elapsed = (perf_counter() - start) * 1000
        indices = search.shortlist(ranking)
        vector = result(specs[indices[0]].key if indices else None, elapsed, tokens)
        base = result(rule["key"], rule["ms"])
        model = generate(text, specs)
        hybrid = base.copy()
        eligible = [s for s in specs if not search.excluded(text, s)]
        if not rule["stop"] and eligible:
            if len(eligible) != len(specs):
                start = perf_counter()
                narrowed, tokens = search.rank(text, eligible)
                elapsed = (perf_counter() - start) * 1000
                indices = search.shortlist(narrowed)
            hybrid = result(None, rule["ms"] + elapsed, tokens)
            if indices:
                check = generate(text, [eligible[i] for i in indices])
                hybrid = {
                    **check,
                    "ms": round(hybrid["ms"] + check["ms"], 4),
                    "embed": tokens,
                }
                if check["key"] != eligible[indices[0]].key:
                    hybrid["key"] = None
        rows.append(
            {
                "kind": kind,
                "text": text,
                "expected": expected,
                "rules": base,
                "vector": vector,
                "model": model,
                "hybrid": hybrid,
                "scores": [[specs[i].key, round(score, 4)] for i, score in ranking],
            }
        )
    print(
        json.dumps(
            {"metrics": summarize(rows), "rows": rows}, ensure_ascii=False, indent=2
        )
    )


if __name__ == "__main__":
    main()
