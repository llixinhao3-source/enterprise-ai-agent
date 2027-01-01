"""Independent named-department connector worker."""

import argparse
import json
import os
import sqlite3
import time

import redis

import connector_gateway
import connector_queue
import governance
import service
import workspace


def tick(space, broker):
    scope = workspace.scope.set(space)
    actor = governance.identity.set(("connector-worker", "worker"))
    try:
        with service.database() as db:
            claim = connector_queue.claim(db, broker, "connector:v1:" + space)
            if claim:
                job, n, version = claim
                return connector_gateway.attempt(db, job, n, False, version)
    finally:
        governance.identity.reset(actor)
        workspace.scope.reset(scope)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--once", action="store_true")
    parser.add_argument("--space")
    args = parser.parse_args()
    spaces = json.loads(os.environ["WORKFLOW_MEMBERS"])
    if not spaces or (args.space and args.space not in spaces):
        parser.error("需配置具名部门")
    broker = redis.Redis.from_url(
        os.environ["REDIS_URL"], socket_timeout=1, socket_connect_timeout=1
    )
    while True:
        busy = False
        for space in [args.space] if args.space else spaces:
            try:
                if tick(space, broker):
                    busy = True
            except (sqlite3.Error, ValueError) as exc:
                if args.once:
                    raise
                print("dispatch deferred", type(exc).__name__)
        if args.once:
            break
        if not busy:
            time.sleep(1)


if __name__ == "__main__":
    main()
