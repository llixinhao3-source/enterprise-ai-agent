"""Run with the worker environment. Only a temporary table and a private queue are used."""

import os
from uuid import uuid4

import psycopg
import redis

import report_worker as w


def verify():
    client = redis.Redis.from_url(os.environ["REDIS_URL"], decode_responses=True)
    original = w.QUEUE
    w.QUEUE = "test:" + uuid4().hex
    try:
        with psycopg.connect(autocommit=True) as db:
            db.execute(
                "CREATE TEMP TABLE report_jobs (LIKE public.report_jobs INCLUDING ALL)"
            )
            key = str(uuid4())
            db.execute(
                "INSERT INTO report_jobs(id,scene,period,source,state) VALUES(%s,'training','2026-02','sample','queued')",
                (key,),
            )
            w.dispatch(db, client)
            w.dispatch(db, client)
            assert client.zcard(w.QUEUE) == 1
            client.delete(w.QUEUE)
            w.dispatch(db, client)
            assert client.zpopmin(w.QUEUE)[0][0] == key
            assert w.claim(db, key)[3] == 1
            assert w.claim(db, key) is None
            db.execute("UPDATE report_jobs SET available=now()-interval '1 second'")
            w.dispatch(db, client)
            assert client.zpopmin(w.QUEUE)[0][0] == key
            assert w.claim(db, key)[3] == 2
            assert not w.finish(db, key, 1, "failed", None, "late worker")
            assert w.finish(db, key, 2, "ready", {"ok": True}, None)
            assert w.claim(db, key) is None
            assert not w.finish(db, key, 2, "failed", None, "duplicate")
            db.execute(
                "UPDATE report_jobs SET state='running',attempts=3,available=now()-interval '1 second',result=NULL"
            )
            w.consume(db, key)
            assert db.execute("SELECT state FROM report_jobs").fetchone() == ("failed",)
        print("PASS queue loss, duplicate delivery, expired lease and stale completion")
    finally:
        client.delete(w.QUEUE)
        w.QUEUE = original


if __name__ == "__main__":
    verify()
