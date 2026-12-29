"""Single request per process. No database access."""
import json
import os
import sys
from runtime import infer


def run(role, data):
    policy = data["policy"]
    text = data["text"]
    model = os.getenv("LOCAL_MODEL")
    if role == "planner":
        return {"tool": policy["tool"], "text": text}
    if role != "reviewer":
        raise ValueError(role)
    valid = data["plan"] == {"text": text, "tool": policy["tool"]}
    valid &= any(word in text for word in policy["required"])
    if valid and model:
        return infer(model, f"符合目标则pass，否则hold。目标{policy['goal']} 请求{text}",
                     ["pass", "hold"])
    return "pass" if valid else "hold"


if __name__ == "__main__":
    print(json.dumps(run(sys.argv[1], json.load(sys.stdin))))
