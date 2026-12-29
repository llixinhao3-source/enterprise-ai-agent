"""In-process plugins are reviewed source code, never client input."""

TOOLS = {}
schemas = []


def tool(name, description, schema=""):
    def register(fn):
        if not name.isidentifier() or not description.strip() or name in TOOLS:
            raise ValueError(f"Invalid or duplicate tool {name}")
        TOOLS[name] = (description, fn)
        if schema:
            schemas.append(schema)
        return fn

    return register


def catalog(scenarios):
    result = {
        key: dict(description=entry[0], scenarios=[]) for key, entry in TOOLS.items()
    }
    for key, policy in scenarios.items():
        if policy["tool"] not in result:
            raise ValueError(f"Unknown tool in {key}")
        result[policy["tool"]]["scenarios"].append(policy["title"])
    return result
