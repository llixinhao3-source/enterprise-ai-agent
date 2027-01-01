"""Read-only sample MCP server. No department database access."""

import json
from pathlib import Path

from mcp.server.fastmcp import FastMCP

app = FastMCP("Sample catalog")
stock = json.loads(
    Path(__file__).with_name("business").joinpath("connectors.json").read_text()
)["stock"]


@app.tool()
def product(code: str) -> dict:
    """Find an item in the public synthetic catalog."""
    return {"code": code, "name": stock.get(code, {}).get("name")}


if __name__ == "__main__":
    app.run(transport="stdio")
