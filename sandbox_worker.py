"""Fixed entrypoint for a one-shot Linux container. No host DB or mounts."""

import json
import resource
import signal
import sqlite3
import sys
from contextlib import closing

from business.actions import SCHEMA, TOOLS
from business.sandbox import WRITES


def evaluate(packet):
    name = packet["tool"]
    if name == "report":
        return TOOLS[name][1](packet["counts"], "")
    table = WRITES[name]
    with closing(sqlite3.connect(":memory:")) as db:
        db.executescript(SCHEMA)
        row = TOOLS[name][1](db, packet["body"])
        body, = db.execute(f"SELECT body FROM {table} WHERE rowid=?", (row,)).fetchone()
        return {"table": table, "body": body}


if __name__ == "__main__":
    # Backstop for a disconnected launcher. The host enforces the shorter deadline.
    signal.alarm(65)
    result = evaluate(json.loads(sys.stdin.buffer.read(65536)))
    usage = resource.getrusage(resource.RUSAGE_SELF)
    print(json.dumps({
        "result": result,
        "cpu_us": round((usage.ru_utime + usage.ru_stime) * 1_000_000),
        "rss_kib": usage.ru_maxrss,
    }, ensure_ascii=False))
