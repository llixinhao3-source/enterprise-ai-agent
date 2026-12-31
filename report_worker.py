"""PostgreSQL owns report state. Redis holds only disposable delivery IDs."""

import json
import logging
import os
import sqlite3
import time
from contextlib import closing
from datetime import date
from decimal import Decimal
from types import SimpleNamespace
from typing import TypedDict

import httpx
import psycopg
import redis
from langgraph.graph import END, START, StateGraph
from psycopg.types.json import Jsonb

import data_center as dc
import governance
import monthly
import sample_documents

logger = logging.getLogger(__name__)
QUEUE = "reports:v8"
MAX_ATTEMPTS = 3


class State(TypedDict, total=False):
    department: str
    creator: str
    scene: str
    period: str
    source: str
    report: dict
    summary: dict


class EmptyMonth(ValueError):
    pass


def read(state):
    scene = state["scene"]
    period = state["period"]
    dc.rule(scene)
    department, creator = state["department"], state["creator"]
    headers = {}
    if department != "@demo":
        member = json.loads(os.environ["WORKFLOW_MEMBERS"])[department][creator]
        headers["Authorization"] = "Bearer " + member["submitter"]
    elif "WORKFLOW_MEMBERS" in os.environ:
        raise EmptyMonth("共享任务不能在具名环境执行。")
    if state["source"] == "library":
        with httpx.Client(timeout=20, trust_env=False) as client:
            response = client.post(
                os.environ["LIBRARY_URL"] + f"/library/{scene}/files/monthly",
                json={"period": period},
                headers=headers,
            )
            response.raise_for_status()
            report = response.json()
            if (
                report.get("department") or "@demo",
                report.get("requester") or "@demo",
            ) != (department, creator):
                raise EmptyMonth("资料身份不一致，已停止生成。")
    elif state["source"] == "sample":
        examples = sample_documents.samples(
            scene, True, date.fromisoformat(period + "-01")
        )
        docs = dc.parse([SimpleNamespace(**f) for f in examples])
        with closing(sqlite3.connect(":memory:")) as db:
            db.executescript(dc.SCHEMA + governance.SCHEMA + monthly.SCHEMA)
            for doc in docs.values():
                dc.save(db, scene, dict(**doc, rev=1))
            report = monthly.overview(db, scene, period, "经营月报", "规则")
    else:
        raise ValueError("unknown source")
    return {"report": report}


def check(state):
    r = state["report"]
    if r["period"] != state["period"] or r["scene"] != state["scene"]:
        raise ValueError("unexpected report")
    for m, offset in zip(r["months"], (0, -1, -2, -12), strict=True):
        if monthly.shift(state["period"], offset) != m["month"]:
            raise ValueError("invalid period")
        confirmed = [
            Decimal(row["values"][0])
            for row in m["rows"]
            if row["status"] == "verified"
        ]
        if (
            len(confirmed) != m["verified"]
            or len(m["rows"]) - len(confirmed) != m["issues"]
        ):
            raise ValueError("count mismatch")
        if (sum(confirmed) if confirmed else None) != (
            Decimal(m["amount"]) if m["amount"] is not None else None
        ):
            raise ValueError("total mismatch")
    if not r["months"][0]["rows"]:
        raise EmptyMonth("所选月份没有可核对的记录，请先发布资料或切换月份。")
    return {
        "summary": {k: r[k] for k in ("unit", "summary", "mom", "yoy", "unmatched")}
    }


def prepare(state):
    r = state["report"]
    months = [
        {k: m[k] for k in ("month", "amount", "verified", "issues")}
        for m in r["months"]
    ]
    entries = []
    for row in r["months"][0]["rows"]:
        refs = [
            {k: e[k] for k in ("name", "rev", "location", "value")}
            for e in row["evidence"]
        ]
        entries.append(
            {
                **{
                    k: row[k]
                    for k in ("key", "owner", "label", "status", "action", "values")
                },
                "refs": refs,
            }
        )
    return {
        "summary": dict(
            **state["summary"],
            months=months,
            entries=entries,
            excluded=len(r["excluded"]),
        )
    }


def build():
    flow = StateGraph(State)
    flow.add_node("read", read)
    flow.add_node("check", check)
    flow.add_node("prepare", prepare)
    flow.add_edge(START, "read")
    flow.add_edge("read", "check")
    flow.add_edge("check", "prepare")
    flow.add_edge("prepare", END)
    return flow.compile()


GRAPH = build()


def dispatch(db, client):
    pending = db.execute(
        """SELECT id,extract(epoch from created) FROM report_jobs
        WHERE state IN ('queued','running') AND available<=now() AND (department='@demo')=%s ORDER BY created LIMIT 100""",
        ("WORKFLOW_MEMBERS" not in os.environ,),
    ).fetchall()
    if pending:
        client.zadd(
            QUEUE, {str(key): float(created) for key, created in pending}, nx=True
        )


def claim(db, key):
    return db.execute(
        """UPDATE report_jobs SET state='running',attempts=attempts+1,
        updated=now(),available=now()+interval '90 seconds'
        WHERE id=%s AND state IN ('queued','running') AND available<=now()
        RETURNING scene,period,source,attempts,department,creator""",
        (key,),
    ).fetchone()


def finish(db, key, attempt, status, result, error):
    return db.execute(
        """UPDATE report_jobs SET state=%s,result=%s,error=%s,updated=now(),
        available=now()+interval '3 seconds' WHERE id=%s AND attempts=%s AND state='running'""",
        (status, Jsonb(result) if result else None, error, key, attempt),
    ).rowcount


def consume(db, key):
    row = claim(db, key)
    if row is None:
        return
    scene, period, source, attempt, department, creator = row
    if attempt > MAX_ATTEMPTS:
        finish(db, key, attempt, "failed", None, "处理多次中断，请重新提交。")
        return
    try:
        result = GRAPH.invoke(
            {
                "scene": scene,
                "period": period,
                "source": source,
                "department": department,
                "creator": creator,
            }
        )["summary"]
    except EmptyMonth as exc:
        finish(db, key, attempt, "failed", None, str(exc))
    except Exception as exc:  # noqa: BLE001 - contain a single failed job
        logger.warning("report %s attempt %s: %s", key, attempt, type(exc).__name__)
        finish(
            db,
            key,
            attempt,
            "failed" if attempt >= MAX_ATTEMPTS else "queued",
            None,
            "处理异常，请检查资料服务后重试。",
        )
    else:
        finish(db, key, attempt, "ready", result, None)


def main():
    client = redis.Redis.from_url(
        os.environ["REDIS_URL"], decode_responses=True, socket_timeout=5
    )
    while True:
        try:
            with psycopg.connect(autocommit=True) as db:
                while True:
                    dispatch(db, client)
                    delivery = client.bzpopmin(QUEUE, timeout=1)
                    if delivery:
                        consume(db, delivery[1])
        except (psycopg.Error, redis.RedisError) as exc:
            logger.warning("waiting for report services: %s", type(exc).__name__)
            time.sleep(2)


if __name__ == "__main__":
    main()
