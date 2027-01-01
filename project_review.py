"""Bind diagnostic results to the delivered bytes. Persist aggregates only."""

import json, hashlib, tempfile, time, math
from pathlib import Path
from collections import Counter
from pydantic import BaseModel, Field
from fastapi import HTTPException
from project_pool import pool


class Request(BaseModel, extra="forbid"):
    line: int = Field(ge=1, le=3, strict=True)
    claim: str = Field(min_length=1, max_length=160)


def prepare(row, req):
    if row["status"] != "done":
        raise HTTPException(409, "请先完成交付")
    plan = json.loads(row["plan"])
    lines = plan["lines"]
    claim = req.claim.strip()
    if not claim or not claim.isprintable():
        raise HTTPException(422, "请填写需要核对的说法")
    if not plan.get("evidence") or len(lines) != 3:
        raise HTTPException(409, "旧任务缺少逐句引用，请重新制作")
    return dict(line=req.line, lines=lines, claim=claim, premise=lines[req.line - 1])


def run(data, row, paths):
    plan = json.loads(row["plan"])
    check = plan["check"]
    assets = {
        "photo.png": (paths[0].read_bytes(), check["asset"]),
        "ref.png": (paths[1].read_bytes(), check["reference"]),
        "video.mp4": (row["video"], json.loads(row["receipt"])["sha256"]),
    }
    with tempfile.TemporaryDirectory() as root:
        for name, (blob, digest) in assets.items():
            if hashlib.sha256(blob).hexdigest() != digest:
                raise HTTPException(409, "文件已变化，停止复核")
            (Path(root) / name).write_bytes(blob)
        result = pool.call(dict(data, folder=root))
    reg = result.get("registration")
    video = result.get("captions")
    if (
        reg
        and (
            reg["reference"] != check["reference"] or reg["candidate"] != check["asset"]
        )
    ) or (video and video["sha256"] != assets["video.mp4"][1]):
        raise HTTPException(409, "复核结果与交付不一致")
    return result


def log(db, key, source, result):
    stats = {
        k: result[k]
        for k in (
            "state",
            "queue_ms",
            "priority",
            "alert",
            "cold",
            "latency_ms",
            "cpu_ms",
            "peak_mib",
            "errors",
            "timings",
        )
        if k in result
    }
    stats.update(
        nli=result.get("nli", {}).get("predicted"),
        image=result.get("registration", {}).get("state"),
        shots=[x["status"] for x in result.get("captions", {}).get("shots", [])],
    )
    db.execute(
        "INSERT INTO model_reviews VALUES(?,?,?,?)",
        (key, source, time.time(), json.dumps(stats)),
    )


def report(db, source):
    rows = []
    outcomes = {}
    manual = set()
    trials = {}
    for r in db.execute(
        """SELECT m.job,m.at,m.metrics,f.category,f.at AS feedback_at
        FROM model_reviews m LEFT JOIN feedback f ON m.job=f.job
        WHERE m.source=? ORDER BY m.at DESC LIMIT 100""",
        (source,),
    ):
        entry = json.loads(r["metrics"])
        rows.append(entry)
        if (
            entry["state"] != "ready"
            or entry["nli"] != "entailment"
            or entry.get("alert", {}).get("flag")
            or entry["image"] in ("local_review", "manual_review")
            or "mismatch" in entry["shots"]
        ):
            manual.add(r["job"])
        if a := entry.get("alert"):
            trial = trials.setdefault(
                a["seq"], dict(version=a["version"], assigned=0, control=0, flags=0)
            )
            trial["assigned" if a["assigned"] else "control"] += 1
            trial["flags"] += int(a["flag"])
        if entry["state"] == "ready":
            outcomes[r["job"]] = (
                "pending"
                if r["feedback_at"] is None
                else "prior"
                if r["feedback_at"] < r["at"]
                else "accepted"
                if r["category"] == "accepted"
                else "rework"
            )
    ready = [x for x in rows if x["state"] == "ready"]

    def p95(values):
        return sorted(values)[math.ceil(0.95 * len(values)) - 1] if values else None

    return dict(
        total=len(rows),
        manual_jobs=len(manual),
        trials=trials,
        rated=sum(v in ("accepted", "rework") for v in outcomes.values()),
        pool=pool.snapshot(),
        queue_p95_ms=p95([x["queue_ms"] for x in ready if "queue_ms" in x]),
        jobs=len(outcomes),
        feedback=dict(Counter(outcomes.values())),
        states=dict(Counter(x["state"] for x in rows)),
        cold=sum(bool(x.get("cold")) for x in ready),
        p95_ms=p95([x["latency_ms"] for x in ready]),
        warm_p95_ms=p95([x["latency_ms"] for x in ready if not x["cold"]]),
        cpu_ms=sum(x.get("cpu_ms", 0) for x in rows),
        peak_mib=max((x.get("peak_mib", 0) for x in rows), default=0),
        stages={
            name: p95([x["timings"][name] for x in ready])
            for name in ("nli", "registration", "captions")
        },
        conflicts=sum(x["nli"] == "contradiction" for x in rows),
        mismatches=sum(x["shots"].count("mismatch") for x in rows),
        image_reviews=sum(
            x["image"] in ("local_review", "manual_review") for x in rows
        ),
    )
