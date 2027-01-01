"""Start a disposable demo with existing named employee authentication."""

import os, sys
from pathlib import Path
from verify_reliability import isolated, SPACES

if __name__ == "__main__":
    import uvicorn

    root = Path(__file__).resolve().parent.parent
    os.environ.setdefault("PREVIEW_LABS", str(root))
    os.environ.setdefault("PREVIEW_IMAGE", str(root / "assets/coffee.png"))
    if not Path(os.environ["PREVIEW_IMAGE"]).is_file():
        sys.exit("请按 PROJECT.md 准备演示图片")
    with isolated() as members:
        print(
            "仅限本机临时演示，关闭后删除任务。请在本机浏览器中打开 http://127.0.0.1:8125"
        )
        print("本次临时员工连接码", members[SPACES[0]]["sam"]["submitter"], flush=True)
        uvicorn.run("api:app", host="127.0.0.1", port=8125, access_log=False)
