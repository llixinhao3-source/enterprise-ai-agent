"""Ablate one synthetic correction using the recorded challenge predictions."""

import json
import project_alerts as alerts

example = dict(
    premise="冲泡前先清洗器具",
    claim="不洗器具就可以冲泡",
    label="contradiction",
    predicted="neutral",
)


def run():
    candidate = alerts.build([example], [])
    before = alerts.fit(alerts.ANCHORS)
    return dict(
        simulated_approval=example,
        anchors_only=alerts.compare(before, alerts.BASE["cases"]),
        candidate=candidate,
        cases=[
            dict(
                domain=r["domain"],
                claim=r["claim"],
                expected=r["label"],
                baseline=r["predicted"],
                anchors_flag=alerts.warn(before, r),
                candidate_flag=alerts.warn(candidate["weights"], r),
            )
            for r in alerts.BASE["cases"]
        ],
    )


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2))
