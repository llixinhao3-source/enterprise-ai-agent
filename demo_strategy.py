"""Export a static report with no department or employee data."""
import json

import strategy
import triage


def report():
    result = {}
    for scene in strategy.SCENES:
        if not strategy.recommendations(scene)["options"]:
            continue
        active = {**triage.candidate(True, triage.DEFAULTS["direct"][scene], []), "revision": 1}
        proposal = {**active, "complex": True, "revision": 2}
        result[scene] = {
            **strategy.recommendations(scene),
            "preview": strategy.replay(scene, active, proposal),
        }
    return result


if __name__ == "__main__":
    print(json.dumps(report(), ensure_ascii=False, indent=2))
