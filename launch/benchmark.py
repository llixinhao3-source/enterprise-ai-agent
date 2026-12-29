"""A repeatable scenario replay against an isolated DB. Never writes to the demo shelf."""

import json
import os
import tempfile
from unittest.mock import patch

from launch import store

CASES = {
    "OR-101": "listed",
    "OR-102": "blocked",
    "OR-103": "blocked",
    "OR-104": "rejected",
    "OR-105": "blocked",
}


def replay():
    rows = []
    with (
        tempfile.TemporaryDirectory() as tmp,
        patch.dict(os.environ, LISTING_DB=tmp + "/demo.db"),
    ):
        for sku, expected in CASES.items():
            row = store.prepare(sku, sku)
            if row["status"] == "pending":
                row = store.review(row["id"], sku == "OR-101")
            rows.append(
                {
                    k: v
                    for k, v in row.items()
                    if k not in ("before", "after", "version", "events")
                }
            )
            assert row["status"] == expected
        with store.database() as db:
            assert db.execute("SELECT sku FROM shelf").fetchall()[0][0] == "OR-101"
            assert db.execute("SELECT count(*) FROM shelf").fetchone()[0] == 1
    return dict(
        simulated=True,
        approval="scripted",
        requests=len(rows),
        eligible=sum(r["status"] != "blocked" for r in rows),
        cases=rows,
    )


if __name__ == "__main__":
    print(json.dumps(replay(), ensure_ascii=False, indent=2))
