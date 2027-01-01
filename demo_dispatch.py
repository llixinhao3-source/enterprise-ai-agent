"""Synthetic departmental snapshots, priced per million tokens."""

import json
import os
from unittest.mock import patch

from dispatch_policy import RULES, preview


def samples():
    routes = {
        "standard": [{"model": "example-a", "protocol": "ollama"}],
        "expert": [{"model": "example-b", "protocol": "chat"}],
    }
    config = {"simple": "standard", "complex_route": "expert", "revision": 1}
    rows = []
    for title, index, price, remaining, blocked in [
        ("择价", 0, "2", "1.00", []),
        ("复杂请求", 1, "12", "1.00", []),
        ("首选暂停", 0, "12", "1.00", ["standard"]),
        ("余额不足", 0, "2", "0.01", []),
        ("缺少单价", 0, None, "1.00", []),
        ("两条暂停", 0, "12", "1.00", ["standard", "expert"]),
    ]:
        prices = {"example-a": {"input": "5", "output": "10"}}
        if price:
            prices["example-b"] = {"input": price, "output": "6"}
        resources = {
            "policies": {"*": {"stages": ["selector"], "cap": None}},
            "budget": {
                "enabled": True,
                "can_start": remaining != "0.01",
                "remaining_cny": remaining,
                "reserve_cny": "0.05",
            },
        }
        health = {
            "routes": [
                {"stage": "selector", "alias": x, "state": "open"} for x in blocked
            ]
        }
        with patch.dict(
            os.environ,
            MODEL_ROUTES=json.dumps(routes),
            MODEL_PRICES=json.dumps(prices),
            INFERENCE_ESCALATE_SIMPLE="1",
            PLANNER_COST_SCENES="logistics",
        ):
            rows.append(
                dict(
                    title=title,
                    **preview(*RULES["examples"][index], config, resources, health),
                )
            )
    return rows


if __name__ == "__main__":
    print(json.dumps(samples(), ensure_ascii=False, indent=2))
