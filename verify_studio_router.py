"""Small opt-in local Ollama probe using disposable departments and synthetic data."""

import json
import os

from test_studio import Studio


def main():
    test = Studio()
    try:
        test.setUp()
        os.environ["MODEL_ROUTES"] = (
            '{"local":[{"protocol":"ollama","model":"qwen2.5:3b"}]}'
        )
        os.environ["STUDIO_ROUTER"] = "local"
        test.call("lead", "publish", test.draft)
        test.spec.update(
            key="room",
            title="会议室预约",
            fields=[{"name": "会议室", "kind": "text", "example": "东厅"}],
            policy="提交会议室名称后由管理员核对可用时间。",
        )
        test.call("lead", "publish", test.draft)
        rows = []
        for text, expected in [
            ("想用望远镜看星星", "observatory"),
            ("帮我订个开会的场地", "room"),
            ("我要请病假", None),
            ("取消观测申请", None),
        ]:
            reply = test.call("sam", "suggest", {"text": text})
            actual = (reply["candidate"] or {}).get("key")
            rows.append({"text": text, "expected": expected, "actual": actual})
        test.assertFalse(test.call()["jobs"])
        print(json.dumps(rows, ensure_ascii=False, indent=2))
    finally:
        test.doCleanups()


if __name__ == "__main__":
    main()
