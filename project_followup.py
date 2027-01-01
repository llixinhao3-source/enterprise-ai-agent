"""One outcome per clarification. Retain choice fingerprints, not extra prompts."""

import json, hashlib, time
from fastapi import HTTPException


def fingerprint(text):
    return hashlib.sha256(text.encode()).hexdigest()


def record(db, key, body, choices):
    answers = [fingerprint(body.text + "，用途为" + c["term"]) for c in choices]
    db.execute(
        "INSERT INTO followups VALUES(?,?,?,?,?,?)",
        (key, body.assistant, json.dumps(answers), "", "", time.time()),
    )


def guard(db, parent, body):
    row = db.execute("SELECT * FROM followups WHERE id=?", (parent,)).fetchone()
    if (
        not row
        or row["outcome"]
        or body.assistant != row["assistant"]
        or fingerprint(body.text) not in json.loads(row["answers"])
    ):
        raise HTTPException(409, "请使用原需求提供的用途选项，或重新提交")


def close(db, parent, job):
    if (
        db.execute(
            "UPDATE followups SET outcome=?,job=? WHERE id=? AND outcome=''",
            ("answered" if job else "abandoned", job, parent),
        ).rowcount
        != 1
    ):
        raise HTTPException(409, "追问已处理")


def report(db, source):
    rows = db.execute(
        """SELECT f.id,f.outcome,f.job,p.status,p.plan,i.usage,c.units FROM followups f
        JOIN requests r ON r.id=f.id LEFT JOIN previews p ON p.id=f.job
        LEFT JOIN inference i ON i.key=f.id LEFT JOIN credits c ON c.job=f.id
        WHERE r.source=? ORDER BY f.at DESC""",
        (source,),
    )
    total = answered = delivered = abandoned = corrected = labeled = units = 0
    examples = []
    for r in rows:
        total += 1
        units += r["units"] or 0
        if r["outcome"] == "abandoned":
            abandoned += 1
        if r["outcome"] != "answered":
            continue
        answered += 1
        delivered += r["status"] == "done"
        plan = json.loads(r["plan"])
        chosen = plan["routing"].get("template")
        calls = json.loads(r["usage"] or "[]")
        model = calls[-1] if calls else {}
        gate = model.get("gate", {})
        predicted = gate.get("prediction")
        if not chosen or predicted in (None, "clarify"):
            continue
        labeled += 1
        corrected += predicted != chosen
        examples.append(
            dict(
                request=r["id"],
                job=r["job"],
                model=model["model"],
                predicted=predicted,
                chosen=chosen,
                reason=gate["result"],
                evidence=gate.get("evidence"),
                gap=model.get("decision_gap"),
                units=r["units"] or 0,
                delivered=r["status"] == "done",
            )
        )

    def rate(n, d):
        return round(100 * n / d, 1) if d else None

    return dict(
        total=total,
        answered=answered,
        waiting=total - answered - abandoned,
        abandoned=abandoned,
        delivered=delivered,
        labeled=labeled,
        corrected=corrected,
        completion_rate=rate(delivered, total),
        abandon_rate=rate(abandoned, total),
        correction_rate=rate(corrected, labeled),
        units=units,
        examples=examples,
        replay=compare(examples),
    )


def compare(examples):
    """Replay saved decisions only. No text, inference or config writes."""
    strategies = []
    for name in ("direct", "conflict", "current"):
        right = wrong = ask = 0
        for x in examples:
            stop = (
                name == "current"
                or name == "conflict"
                and x.get("evidence")
                and x["evidence"] != x["predicted"]
            )
            if stop:
                ask += 1
            elif x["predicted"] == x["chosen"]:
                right += 1
            else:
                wrong += 1
        strategies.append(dict(strategy=name, right=right, wrong=wrong, ask=ask))
    return strategies
