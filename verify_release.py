"""Prove release denial against a separately labelled synthetic department backlog."""

import json
import os
import tempfile
from unittest.mock import patch

import media_release
import media_replay
import service
from media_planning import ROOT


def verify():
    extra = json.loads((ROOT / "media_challenge.json").read_text())
    original = media_replay.fixtures(False)
    with (
        patch.dict(media_release.CONFIG, safeguards=None),
        patch("media_replay.fixtures", return_value=original),
        tempfile.TemporaryDirectory() as tmp,
        patch.dict(os.environ, TASK_DB=tmp + "/db"),
        service.database() as db,
    ):
        for i, (_, text, expected) in enumerate(extra):
            with db:
                media_release.add(db, 1, str(i), "correction", "ask", text, expected)
            media_release.review(db, i + 1, text, expected)
        report = media_release.replay(db)
        try:
            media_release.rollout(db, 0, 10, report["id"])
        except ValueError:
            if report["allowed"] or media_release.latest(db)[1]:
                raise
            report["publish"] = "blocked"
        else:
            raise RuntimeError("Unexpected release, inspect challenge results")
        return report


if __name__ == "__main__":
    print(json.dumps(verify(), ensure_ascii=False, indent=2))
