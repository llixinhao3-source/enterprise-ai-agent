"""Only use against a fresh isolated stack configured with members.py example."""

import json
import os
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from smoke import wait

console, library = sys.argv[1:]
wait(console)
users = json.loads(os.environ["WORKFLOW_MEMBERS"])
ops = users["demo.ops"]
hr = users["demo.hr"]
admin = ops["lead"]["admin"]
alice = ops["alice"]["submitter"]
bob = ops["bob"]["reviewer"]


def call(path, key, body=None, status=200):
    url = library + path if path.startswith("/library") else console + "/reports" + path
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = "Bearer " + key
    try:
        with urlopen(
            Request(
                url,
                headers=headers,
                data=None if body is None else json.dumps(body).encode(),
            ),
            timeout=30,
        ) as r:
            assert r.status == status
            return json.load(r)
    except HTTPError as exc:
        if exc.code != status:
            raise


call("", None, status=401)
call("/audit", alice, status=403)
call("/improvement/support", alice, status=403)
call("/improvement/support", bob, status=403)
report = call("/improvement/support", admin)
assert report["size"] == 4 and report["rollout"]["history"] == []
call("/operations", alice, status=403)
call("/operations", bob, status=403)
metrics = call("/operations?period=2026-01", admin)
assert metrics["value"]["department"]["total"] == metrics["total"]
assert metrics["department"] == "demo.ops" and not metrics["peers"]
assert call("/me", admin)["roster"]["alice"] == ["reviewer", "submitter"]
assert not call("/me", bob)["roster"]
path = "/library/operations/files"
files = call(path + "/examples?history=true", admin)
data = {"files": files}
data["token"] = call(path + "/preview", admin, data)["token"]
call(path + "/publish", admin, data)
body = {
    "id": str(uuid.uuid4()),
    "scene": "operations",
    "period": datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m"),
    "source": "library",
}
call("", bob, body, 403)
call("", alice, body, 202)
call("", alice, body, 202)
key = "/" + body["id"]
for _ in range(60):
    row = call(key, bob)
    if row["state"] == "ready":
        break
    time.sleep(1)
assert row["state"] == "ready" and row["result"]["months"][0]["amount"] == "100.00", (
    row["state"]
)
assert row["creator"] == "alice"
call(key, ops["sam"]["submitter"], status=404)
call(key, hr["alice"]["submitter"], status=404)
assert not call("", hr["bob"]["reviewer"])
review = {"decision": "approved"}
call(key + "/review", alice, review, 403)
call(key + "/review", ops["alice"]["reviewer"], review, 403)
call(key + "/review", hr["bob"]["reviewer"], review, 404)
call(key + "/review", bob, review)
call(key + "/review", bob, review, 409)
assert call(key, alice)["reviewer"] == "bob"
events = [e for e in call("/audit", admin) if e["job"] == body["id"]]
assert [(e["actor"], e["action"]) for e in events] == [
    ("bob", "approved"),
    ("alice", "submitted"),
]
assert not call("/audit", hr["lead"]["admin"])
print(
    "PASS named identity, published records, department and owner visibility, self-review denial, audit"
)
