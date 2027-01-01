"""Compare policy + classifier combinations without charging the demo ledger."""

import csv, json, os, sys, subprocess
from pathlib import Path
from fastapi import HTTPException


def classify(p, text, model):
    import preview_planner, project_plugins

    calls = []
    try:
        project_plugins.run(p, "input", text)
        _, routing = preview_planner.select(
            dict(p, model=model), text, lambda rows, cost: calls.extend(rows)
        )
        return routing["template"], len(calls), calls[0] if calls else {}
    except HTTPException as e:
        if e.status_code != 422:
            raise
        return "clarify", len(calls), calls[0] if calls else {}


def run(qwen, bge):
    proc = subprocess.Popen(
        [
            os.getenv("PREVIEW_PYTHON", sys.executable),
            "verify_preview_model.py",
            qwen,
            "--serve",
            "--bge",
            bge,
        ],
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        models = {"planner": "Qwen2.5-0.5B-Instruct", "semantic": "bge-small-zh-v1.5"}
        os.environ.update(
            OLLAMA_LOCAL_PORT=str(int(proc.stdout.readline())),
            INFERENCE_TIMEOUT_SECONDS="60",
            MODEL_ROUTES=json.dumps(
                {a: [dict(protocol="ollama", model=m)] for a, m in models.items()}
            ),
        )
        projects = {}
        for path in [
            Path("business/preview_project.json"),
            *Path("business/projects").glob("*.json"),
        ]:
            p = json.loads(path.read_text())
            projects[p["project"]] = p
        out = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
        out.writerow(
            [
                "set",
                "project",
                "expected",
                "text",
                "rules",
                "planner",
                "semantic",
                "planner_calls",
                "semantic_calls",
                "planner_gap",
                "semantic_gap",
                "planner_raw",
                "semantic_raw",
                "planner_gate",
                "semantic_gate",
            ]
        )
        for name in (
            ("unseen",)
            if "--unseen" in sys.argv
            else ("cases", "holdout", "industry", "challenge", "followup")
        ):
            with open("business/project_" + name + ".tsv") as f:
                for key, expected, text in csv.reader(f, delimiter="\t"):
                    results = [classify(projects[key], text, k) for k in ("", *models)]
                    out.writerow(
                        [
                            name,
                            key,
                            expected,
                            text,
                            *[r[0] for r in results],
                            *[r[1] for r in results[1:]],
                            *[r[2].get("decision_gap", "") for r in results[1:]],
                            *[
                                r[2].get("gate", {}).get("prediction", r[0])
                                for r in results[1:]
                            ],
                            *[
                                r[2].get("gate", {}).get("result", "not_applied")
                                for r in results[1:]
                            ],
                        ]
                    )
                    sys.stdout.flush()
    finally:
        proc.terminate()
        proc.wait(timeout=10)


if __name__ == "__main__":
    run(*sys.argv[1:3])
