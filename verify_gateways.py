"""Exercise both loopback adapters and one missing-model failover, without approval."""

import json
import os
import tempfile
from pathlib import Path
from unittest.mock import patch

import budget
import service

NATIVE = {"protocol": "ollama", "model": "qwen2.5:3b"}
CHAT = {"protocol": "chat", "model": "qwen2.5:3b"}
ROUTES = {
    "native": [NATIVE],
    "chat": [CHAT],
    "backup": [{"protocol": "ollama", "model": "unavailable-demo-65:missing"}, CHAT],
}
CASES = [
    ("support", "打印机卡纸请报修"),
    ("support", "麻烦处理一下走廊打印机的漏墨故障。"),
    ("training", "课程已结束，请归档资料。"),
    ("logistics", "货物破损请登记并开一张跟进工单"),
]


def run():
    samples = []
    with (
        tempfile.TemporaryDirectory() as tmp,
        patch.dict(
            os.environ,
            TASK_DB=tmp + "/tasks.db",
            LOCAL_MODEL="",
            AGENT_RAG="tags",
            MODEL_ROUTES=json.dumps(ROUTES),
            GEN_INPUT_CNY_PER_M="1",
            GEN_OUTPUT_CNY_PER_M="2",
        ),
    ):
        with service.database() as db:
            budget.configure(db, 0, "1", "0.01")
        for scenario, text in CASES:
            for name in ROUTES:
                os.environ["AGENT_PLANNERS"] = json.dumps({"default": name})
                job = service.inspect_job(
                    service.propose(scenario, text, auto_plan=True)
                )
                usage = job["context"]["usage"][0]
                if (
                    job["attempts"]
                    or usage["protocol"] != ROUTES[name][-1]["protocol"]
                    or [e["status"] for e in usage["refused"]]
                    != ([404] if name == "backup" else [])
                ):
                    raise ValueError("Unexpected gateway response")
                samples.append(
                    {
                        "scenario": scenario,
                        "text": text,
                        "status": job["status"],
                        "choice": job["context"]["selection"]["choice"],
                        "usage": usage,
                    }
                )
                print(scenario, name, job["status"], flush=True)
        with service.database() as db:
            ledger = budget.summary(db)
            if (
                ledger["unsettled"]
                or db.execute("SELECT count(*) FROM tool_receipt").fetchone()[0]
            ):
                raise ValueError("Unexpected budget or execution")
        return {"samples": samples, "usage": ledger["stages"]}


if __name__ == "__main__":
    Path("gateway-run.json").write_text(
        json.dumps(run(), ensure_ascii=False, indent=2) + "\n"
    )
