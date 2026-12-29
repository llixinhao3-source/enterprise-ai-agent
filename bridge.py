from mcp.server.fastmcp import FastMCP
from service import propose, inspect_job, SCENARIOS

server = FastMCP("Local workflows")


@server.tool()
def scenarios() -> dict:
    """List available business scenarios and input examples."""
    return SCENARIOS


@server.tool()
def submit(scenario: str, text: str) -> dict:
    """Propose a job for manual approval. Never executes the action."""
    return inspect_job(propose(scenario, text))


@server.tool()
def status(job: int) -> dict:
    """Read the local job and review trail."""
    return inspect_job(job)


if __name__ == "__main__":
    server.run(transport="stdio")
