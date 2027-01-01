"""Recompute baseline and V21 auxiliary alerts with pinned local weights."""

import json, sys
from pathlib import Path
from project_scope_eval import cases
import project_alerts
from verify_project_candidate import example

if __name__ == "__main__":
    sys.path.insert(0, str(Path(sys.argv[1]).resolve() / "enterprise-rag-eval"))
    import multilingual_nli

    nli = multilingual_nli.load(sys.argv[2])
    weights = project_alerts.build([example], [])["weights"]
    rows = []
    for r in cases("--bounds" in sys.argv):
        pred = nli(r["premise"], r["claim"])
        rows.append(dict(r, **pred, flag=project_alerts.warn(weights, dict(r, **pred))))
    print(
        json.dumps(
            dict(revision=multilingual_nli.REV, rows=rows), ensure_ascii=False, indent=2
        )
    )
