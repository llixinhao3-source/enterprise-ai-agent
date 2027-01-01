"""Each stdio session exposes one pre-authorized operation with fixed inputs."""

import asyncio, json, os, sys, subprocess, tempfile
from pathlib import Path

TOOLS = {
    "search": "enterprise-rag-eval/project_search.py",
    "inspect": "jewelry-ai-retouch/project_check.py",
    "render": "ai-video-studio/project_preview.py",
}


def local(tool, payload):
    runner = Path(os.environ["PREVIEW_LABS"]).resolve() / TOOLS[tool]
    env = {
        k: os.environ[k]
        for k in ("PATH", "LANG", "PREVIEW_FONT", "TMPDIR", "HOME")
        if k in os.environ
    }
    args = [str(runner)]
    if tool == "search":
        args = [
            str(Path(__file__).with_name("project_pipeline.py")),
            str(runner.parent),
        ]
        if os.getenv("PREVIEW_BGE"):
            env["BGE_DIR"] = os.environ["PREVIEW_BGE"]
            env["OMP_NUM_THREADS"] = "2"
    result = subprocess.run(
        [os.environ.get("PREVIEW_PYTHON", sys.executable), *args],
        input=json.dumps(payload),
        text=True,
        env=env,
        capture_output=True,
        check=True,
        timeout=110,
    )
    return json.loads(result.stdout)


def serve(path):
    from mcp.server.fastmcp import FastMCP

    name, payload = json.loads(Path(path).read_text())
    if name not in TOOLS:
        raise ValueError("unknown capability")
    server = FastMCP("project-preview", log_level="ERROR")
    used = False

    @server.tool(name=name)
    def run_approved() -> dict:
        """Execute the scoped project operation once."""
        nonlocal used
        if used:
            raise ValueError("already used")
        used = True
        return {"value": local(name, payload)}

    server.run(transport="stdio")


async def call(tool, payload):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    env = {
        k: os.environ[k]
        for k in (
            "PREVIEW_LABS",
            "PREVIEW_PYTHON",
            "PREVIEW_BGE",
            "PREVIEW_FONT",
            "PATH",
            "LANG",
            "TMPDIR",
            "HOME",
        )
        if k in os.environ
    }
    with tempfile.TemporaryDirectory() as tmp:
        req = Path(tmp) / "request.json"
        req.write_text(json.dumps([tool, payload]))
        params = StdioServerParameters(
            command=sys.executable,
            args=[str(Path(__file__).resolve()), str(req)],
            env=env,
        )
        async with (
            asyncio.timeout(125),
            stdio_client(params) as streams,
            ClientSession(*streams) as session,
        ):
            await session.initialize()
            if [t.name for t in (await session.list_tools()).tools] != [tool]:
                raise RuntimeError("registration mismatch")
            result = await session.call_tool(tool, {})
            if result.isError:
                raise RuntimeError("operation failed")
            return (result.structuredContent or json.loads(result.content[0].text))[
                "value"
            ]


if __name__ == "__main__":
    serve(sys.argv[1])
