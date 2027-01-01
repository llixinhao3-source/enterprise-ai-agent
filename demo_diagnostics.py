"""Generate synthetic trace examples using a real temporary studio."""

import json
import os
from unittest.mock import patch

import test_connectors


def demo():
    c = test_connectors.Connectors()
    try:
        c.setUp()
        form = c.publish("calendar")
        job = c.approve(form)
        c.deliver(job, outage=True)
        c.deliver(job, 1)
        c.deliver(c.approve(form))
        c.spec["model"] = "local"
        sample = {
            "kind": "generation",
            "model": "sample",
            "input": 800,
            "output": 40,
            "calls": 1,
        }
        with (
            patch.dict(
                os.environ,
                MODEL_ROUTES='{"local":[{"protocol":"ollama","model":"sample"}]}',
                MODEL_PRICES='{"sample":{"input":"2","output":"10"}}',
            ),
            patch(
                "service.dispatch", return_value={"choice": "符合", "usage": [sample]}
            ),
        ):
            c.call("lead", "publish", c.draft)
            c.approve(c.form)
        return c.call()["diagnostics"]
    finally:
        c.doCleanups()


if __name__ == "__main__":
    print(json.dumps(demo(), ensure_ascii=False, indent=2))
