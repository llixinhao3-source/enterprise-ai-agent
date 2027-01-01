"""A project-local logistic conflict detector, advisory only."""

import json, re, unicodedata
from pathlib import Path
from fastapi import HTTPException
from project_corrections import digest, samples

ROOT = Path(__file__).resolve().parent / "business"


def read(name):
    return json.loads((ROOT / f"project_{name}.json").read_text())


RULES = read("alerts")
BASE = read("alert_baseline")
ANCHORS = read("anchors")
CONFLICT = "contradiction"


def normalize(text):
    return re.sub(r"[\W_]+", "", unicodedata.normalize("NFKC", text).casefold())


def features(row):
    a, b = normalize(row["premise"]), normalize(row["claim"])

    def has(group, text):
        return int(any(re.search(w, text) for w in RULES[group]))

    risk = has("risk", b)
    scope = has("scope", a)
    overlap = len(set(a) & set(b)) / max(1, len(set(a) | set(b)))
    return [
        1,
        risk,
        scope,
        risk * scope,
        has("limit", a),
        overlap,
        overlap * risk,
        has("risk", a),
    ]


def fit(rows):
    import numpy as np

    X = np.asarray([features(r) for r in rows])
    y = np.asarray([r["label"] == CONFLICT for r in rows], dtype=float)
    w = np.zeros(X.shape[1])
    for _ in range(400):
        w -= 0.35 * (X.T @ (1 / (1 + np.exp(-(X @ w))) - y) / len(y) + 0.008 * w)
    return w.round(9).tolist()


def warn(weights, r):
    import math

    return (
        r["predicted"] != CONFLICT
        and 1 / (1 + math.exp(-sum(w * x for w, x in zip(weights, features(r)))))
        >= RULES["threshold"]
    )


def compare(weights, rows):
    missed = false_alarms = recovered = extra = positives = 0
    for r in rows:
        conflict = r["label"] == CONFLICT
        positives += conflict
        missed += conflict and r["predicted"] != CONFLICT
        false_alarms += not conflict and r["predicted"] == CONFLICT
        if warn(weights, r):
            recovered += conflict
            extra += not conflict
    return dict(
        total=len(rows),
        positives=positives,
        missed=missed,
        recovered=recovered,
        false_alarms=false_alarms,
        extra=extra,
    )


def build(train, evaluation):
    if len(train) < RULES["min_train"]:
        raise HTTPException(409, "请先审核训练样本")
    if len(train) + len(evaluation) > RULES["max_rows"]:
        raise HTTPException(409, "样本超过在线训练上限，请离线评测")

    def sources(rows):
        return {normalize(r["premise"]) for r in rows}

    public = BASE["cases"]
    if sources(train + ANCHORS) & sources(evaluation + public) or sources(
        evaluation
    ) & sources(public):
        raise HTTPException(409, "训练集与评测集或两组评测使用相同原文，请按原文分组")
    weights = fit(ANCHORS + train)
    test = compare(weights, public)
    local = compare(weights, evaluation)
    reasons = []
    if not test["recovered"]:
        reasons.append("跨行业测试没有补获冲突")
    if test["extra"] or local["extra"]:
        reasons.append("出现新增误报")
    if not 0 < local["positives"] < local["total"]:
        reasons.append("项目评测需同时包含冲突与非冲突")
    return dict(
        weights=weights,
        approved=len(train),
        anchors=len(ANCHORS),
        public=test,
        local=local,
        reasons=reasons,
    )


def dataset(db, p, source):
    return tuple(
        list(samples(db, p, source, use, internal=True))
        for use in ("train", "evaluation")
    )


def fingerprint(data):
    return digest(RULES, BASE, ANCHORS, data)


def latest(db, source):
    row = db.execute(
        "SELECT * FROM alert_history WHERE source=? ORDER BY seq DESC LIMIT 1",
        (source,),
    ).fetchone()
    return dict(row) if row else dict(seq=0, version=0, percent=0)


def current(db, source, state):
    return db.execute(
        "SELECT * FROM alert_models WHERE source=? AND version=?",
        (source, state["version"]),
    ).fetchone()


def status(db, p, source):
    state = latest(db, source)
    data = dataset(db, p, source)
    model = current(db, source, state)
    valid = bool(model and model["stamp"] == fingerprint(data))
    history = [
        dict(r)
        for r in db.execute(
            "SELECT seq,version,percent,action FROM alert_history WHERE source=? ORDER BY seq DESC LIMIT 8",
            (source,),
        )
    ]
    return dict(
        seq=state["seq"],
        version=state["version"],
        percent=state["percent"] if valid else 0,
        stale=bool(model and not valid),
        train=len(data[0]),
        evaluation=len(data[1]),
        report=json.loads(model["report"]) if valid else None,
        history=history,
        options=RULES["canary"],
    )


def change(db, p, source, expected, action, percent):
    state = latest(db, source)
    if state["seq"] != expected:
        raise HTTPException(409, "版本已变化，请刷新")
    version = state["version"]
    data = dataset(db, p, source)
    stamp = fingerprint(data)
    model = current(db, source, state)
    valid = bool(model and model["stamp"] == stamp)
    if action == "train":
        if percent or valid and state["percent"]:
            raise HTTPException(409, "请先回滚当前灰度版本")
        if valid:
            raise HTTPException(409, "样本未变化，无需重复训练")
        report = build(*data)
        weights = report.pop("weights")
        version += 1
        db.execute(
            "INSERT INTO alert_models VALUES(?,?,?,?,?)",
            (
                source,
                version,
                stamp,
                json.dumps(weights),
                json.dumps(report, ensure_ascii=False),
            ),
        )
    elif action == "canary":
        if (
            not valid
            or state["percent"]
            or percent not in RULES["canary"]
            or json.loads(model["report"])["reasons"]
        ):
            raise HTTPException(409, "当前候选未满足灰度要求")
    elif action != "rollback" or percent or not state["percent"]:
        raise HTTPException(409, "没有可回滚的灰度")
    db.execute(
        "INSERT INTO alert_history VALUES(?,?,?,?,?)",
        (source, expected + 1, version, percent, action),
    )
    return status(db, p, source)


def apply(db, p, source, key, data, result):
    if not result.get("nli"):
        return result
    state = latest(db, source)
    if not state["percent"]:
        return result
    model = current(db, source, state)
    if not model or model["stamp"] != fingerprint(dataset(db, p, source)):
        return result
    assigned = int(digest(source, key)[:8], 16) % 100 < state["percent"]
    flag = assigned and warn(
        json.loads(model["weights"]), dict(data, predicted=result["nli"]["predicted"])
    )
    return dict(
        result,
        alert=dict(
            version=state["version"], seq=state["seq"], assigned=assigned, flag=flag
        ),
    )
