"""Compare two orders under identical policies, without creating jobs."""

import json
from launch.pipeline import config, run
from launch.workflow import DEFAULT


def compare():
    cfg = config()
    result = []
    for order in (["image", "title"], ["title", "image"]):
        plan = dict(DEFAULT, order=order, extra_bans=["镜面"])
        cases = []
        for item in cfg["catalog"]:
            row = run(cfg, item["sku"], plan)
            cases.append({k: row[k] for k in ("sku", "reason", "trace", "retouched")})
        result.append(
            {
                "plan": plan,
                "image_calls": sum(c["retouched"] for c in cases),
                "cases": cases,
            }
        )
    assert [r["reason"] for r in result[0]["cases"]] == [
        r["reason"] for r in result[1]["cases"]
    ]
    return result


if __name__ == "__main__":
    print(json.dumps(compare(), ensure_ascii=False, indent=2))
