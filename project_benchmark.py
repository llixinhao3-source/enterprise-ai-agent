"""Run the real policy router on fixed synthetic cases, without rendering media."""

import os, sys, json, subprocess
from pathlib import Path


def cases(holdout=False):
    rows = [
        line.split("\t")
        for line in Path(
            "business/project_holdout.tsv" if holdout else "business/project_cases.tsv"
        )
        .read_text()
        .splitlines()
    ]
    if len(rows) != (20 if holdout else 100) or len({r[2] for r in rows}) != len(rows):
        raise ValueError("check case count and uniqueness")
    return rows


def evaluate(alias="", baseline=False, holdout=False):
    import project_catalog, preview_planner
    from fastapi import HTTPException

    projects = {p["project"]: p for p in project_catalog.catalog()}
    results = []
    for project, expected, text in cases(holdout):
        policy = dict(projects[project], model=alias)
        if baseline or (holdout and "--first-pass" in sys.argv):
            policy.pop("stop_terms", None)
        if baseline:
            policy.pop("unsupported", None)
            policy.pop("intent_evidence", None)
        assert expected == "clarify" or expected in policy["templates"]
        usage = []
        try:
            _, route = preview_planner.select(
                policy, text, lambda rows, cost: usage.extend(rows)
            )
            actual = route["template"]
        except HTTPException as e:
            if e.status_code != 422:
                raise
            actual = "clarify"
        results.append(
            dict(
                project=project,
                text=text,
                expected=expected,
                actual=actual,
                input_tokens=sum(x["input"] for x in usage),
                called=bool(usage),
            )
        )
    neg = [x for x in results if x["expected"] == "clarify"]
    good = sum(x["expected"] == x["actual"] for x in results)
    refused = sum(x["actual"] == "clarify" for x in neg)
    return dict(
        correct=good,
        positive_correct=good - refused,
        negative_refused=refused,
        negative_total=len(neg),
        total_refused=sum(x["actual"] == "clarify" for x in results),
        model_calls=sum(x["called"] for x in results),
        input_tokens=sum(x["input_tokens"] for x in results),
        results=results,
    )


def main():
    os.environ["PREVIEW_PROJECTS"] = str(Path("business/projects").resolve())
    encoder = "--encoder" in sys.argv
    label = "bge" if encoder else "qwen"
    runner = None
    try:
        if len(sys.argv) > 1 and not sys.argv[1].startswith("--"):
            runner = subprocess.Popen(
                [
                    os.environ.get("PREVIEW_PYTHON", sys.executable),
                    "verify_preview_model.py",
                    sys.argv[1],
                    "--serve",
                    *(["--encoder"] if encoder else []),
                ],
                stdout=subprocess.PIPE,
                text=True,
            )
            port = int(runner.stdout.readline())
            os.environ.update(
                OLLAMA_LOCAL_PORT=str(port),
                INFERENCE_TIMEOUT_SECONDS="60",
                MODEL_ROUTES=json.dumps(
                    {
                        "planner": [
                            dict(
                                protocol="ollama",
                                model="bge-small-zh-v1.5"
                                if encoder
                                else "Qwen2.5-0.5B-Instruct",
                            )
                        ]
                    }
                ),
            )
        report = {"rules": evaluate(), "v8_rules": evaluate(baseline=True)}
        if runner:
            report[label] = evaluate("planner")
            if not encoder:
                report["v8_qwen"] = evaluate("planner", True)
        report["holdout_rules"] = evaluate(holdout=True)
        if runner:
            report["holdout_" + label] = evaluate("planner", holdout=True)
        for v in report.values():
            # Optional what-if price, in yuan per million scoring input tokens.
            from decimal import Decimal

            rate = os.environ.get("BENCH_INPUT_CNY")
            v["input_cny_per_million"] = rate
            v["scenario_cny"] = (
                str(Decimal(rate) * v["input_tokens"] / 1000000) if rate else None
            )
        print(json.dumps(report, ensure_ascii=False, indent=2))
    finally:
        if runner:
            runner.terminate()
            runner.wait(timeout=10)


if __name__ == "__main__":
    main()
