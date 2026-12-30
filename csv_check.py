"""Fixed container entrypoint. No user scripts, paths, formulas or external IO."""

import csv
import io
import json
import sys


def analyze(raw):
    if not 0 < len(raw) <= 65536:
        raise ValueError("size")
    rows = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    header = [field.strip() for field in next(rows, [])]
    if not 1 <= len(header) <= 64 or not all(header) or len(set(header)) != len(header):
        raise ValueError("header")
    count = missing = 0
    for row in rows:
        if len(row) != len(header) or count >= 2000:
            raise ValueError("shape")
        count += 1
        missing += sum(not field.strip() for field in row)
    return {"rows": count, "columns": len(header), "empty_cells": missing}


if __name__ == "__main__":
    print(json.dumps(analyze(sys.stdin.buffer.read(65537))))
