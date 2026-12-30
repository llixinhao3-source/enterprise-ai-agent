"""Separate post-tuning check. Never grants rollout permission."""

import json
import os

from media_planning import ROOT
from media_replay import compare

if __name__ == "__main__":
    cases = json.loads((ROOT / "media_unseen.json").read_text())
    results = compare(cases, os.environ["MEDIA_MODEL"])
    results.pop("allowed")
    print(json.dumps(results, ensure_ascii=False, indent=2))
