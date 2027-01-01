"""Start a disposable demo with existing named employee authentication."""

import os, sys
from pathlib import Path
from verify_reliability import isolated, SPACES

if __name__ == "__main__":
    import uvicorn

    root = Path(__file__).resolve().parent.parent
    os.environ.setdefault("PREVIEW_LABS", str(root))
    os.environ.setdefault(
        "PREVIEW_PROJECTS", str(Path(__file__).resolve().parent / "business/projects")
    )
    os.environ.setdefault(
        "PREVIEW_IMAGE", str(Path(os.environ["PREVIEW_LABS"]) / "assets/coffee.png")
    )
    if not Path(os.environ["PREVIEW_IMAGE"]).is_file():
        sys.exit("请按 PROJECT.md 准备演示图片")
    from preview_project import background

    os.environ.setdefault("PREVIEW_TRANSPORT", "mcp")
    os.environ["PREVIEW_ASYNC"] = "1"
    routes = os.getenv("MODEL_ROUTES", "{}")
    with isolated() as members, background():
        os.environ["MODEL_ROUTES"] = routes
        print(
            "仅限本机临时演示，关闭后删除任务。请在本机浏览器中打开 http://127.0.0.1:8125"
        )
        print("本次临时员工连接码", members[SPACES[0]]["sam"]["submitter"], flush=True)
        print("本次临时管理员连接码", members[SPACES[0]]["lead"]["admin"], flush=True)
        print("本次临时审批码", members[SPACES[0]]["amy"]["reviewer"], flush=True)
        for user, position in [
            ("sam", "submitter"),
            ("amy", "reviewer"),
            ("lead", "admin"),
        ]:
            print(
                "第二部门临时连接码",
                position,
                members[SPACES[1]][user][position],
                flush=True,
            )
        uvicorn.run("api:app", host="127.0.0.1", port=8125, access_log=False)
