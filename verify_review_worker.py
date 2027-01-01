"""Isolate the verifier on fixed synthetic plan pairs. No jobs or approvals."""

import json
import os
from unittest.mock import patch

import model_checks
import service
from benchmark_routing import PRICES
from verify_reliability import isolated, require


def run():
    model = "qwen2.5:3b"
    version = model_checks.identities([model])[model]
    rows = []
    with (
        isolated(),
        patch.dict(
            os.environ, MODEL_PRICES=json.dumps(PRICES), INFERENCE_TIMEOUT_SECONDS="30"
        ),
    ):
        for text, steps, expected in [
            ("打印机卡纸请报修", ["ticket"], "一致"),
            ("打印机卡纸请报修，另存笔记", ["ticket"], "遗漏"),
            ("打印机卡纸请报修", ["ticket", "note"], "多办"),
            ("打印机卡纸怎么处理？", ["ticket"], "意图不明"),
        ]:
            data = {
                "scenario": "support",
                "model": model,
                "source": "设备故障可提交报修工单。",
                "goal": service.SCENARIOS["support"]["goal"],
                "text": text,
                "actions": steps,
            }
            result = service.metered("verifier", data)
            rows.append(
                {"text": text, "actions": steps, "expected": expected, **result}
            )
    require(model_checks.identities([model])[model] == version, "model changed")
    return {
        "model": model,
        "digest": version.removeprefix("sha256:")[:12],
        "rows": rows,
    }


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
