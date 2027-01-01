"""Only use against a fresh isolated stack configured with members.py example."""

import json
import os
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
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
                method="PUT" if path.startswith("/studio/") and body else None,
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

spec = json.loads((Path(__file__).resolve().parents[1] / "business/studio_example.json").read_text())
spec["submitter"] = "sam"
draft = {"spec": spec, "revision": 0}
call("/studio/publish", alice, draft, 403)
assert call("/studio/preview", admin, draft)["passed"]
assert call("/studio/publish", admin, draft)["revision"] == 1
assert not call("/studio", hr["lead"]["admin"])["versions"]
form = {
    "key": spec["key"],
    "revision": 1,
    "values": {f["name"]: f["example"] for f in spec["fields"]},
}
sam = ops["sam"]["submitter"]
job = call("/studio/submit", sam, form)["job"]
assert not call("/studio", alice)["jobs"]
vote = {"job": job, "approved": True}
assert call("/studio/vote", bob, vote)["status"] == "pending"
assert call("/studio/vote", ops["alice"]["reviewer"], vote)["status"] == "done"
assert call("/studio", sam)["jobs"][0]["approval"]["approved"] == 2
print("PASS business studio, two named votes and tool execution")

desk = json.loads((Path(__file__).resolve().parents[1] / "business/intent_desk.json").read_text())
source = {"title": "场地手册", "body": desk["sample"]["answer"], "department": True}
call("/library/support/sources", admin, source)
question = {"text": "麻烦查一下会议室钥匙放在哪"}
assert call("/studio/lookup", sam, question)["hits"][0]["text"] == source["body"]
assert not call("/studio/lookup", hr["sam"]["submitter"], question)["hits"]
month = call("/studio/usage", sam)["month"]
call("/library/support/sources", admin, {
    "title": desk["metricTitle"], "body": f"{month},东厅,35,100\n{month},西厅,40,50", "department": True,
})
assert call("/studio/usage", sam)["rate"] == 50
items = []
for name in ("book", "notify"):
    template = desk["templates"][name]
    call("/studio/publish", admin, {"spec": template, "revision": 0})
    items.append({"key": template["key"], "revision": 1,
                  "values": {f["name"]: f["example"] for f in template["fields"]}})
preview = " · ".join([desk["noticePrefix"], *items[0]["values"].values(), *items[1]["values"].values()])
booking, notice = call("/studio/bundle", sam, {"items": items, "preview": preview})["jobs"]
withdraw = {"job": booking, "revision": 1, "approved": 0}
call("/studio/withdraw", alice, withdraw, 409)
assert call("/studio/withdraw", sam, withdraw)["status"] == "withdrawn"
assert call("/studio/vote", bob, {"job": notice, "approved": True})["status"] == "done"
print("PASS scoped lookup, usage, paired drafts and guarded withdrawal")

setting = {"name": "calendar", "enabled": True, "revision": 0}
call("/studio/register", sam, setting, 403)
call("/studio/register", admin, setting)
calendar = {**desk["templates"]["book"], "connector":"calendar"}
call("/studio/publish", admin, {"spec":calendar, "revision":1})
request = {**items[0], "revision":2}
first = call("/studio/submit", sam, request)["job"]
delivery = {"job":first, "expected":0}
call("/studio/deliver", admin, delivery, 409)
call("/studio/vote", bob, {"job":first, "approved":True})
call("/studio/deliver", hr["lead"]["admin"], delivery, 409)
assert call("/studio/deliver", admin, {**delivery, "outage":True})["state"] == "retry"
delivery["expected"] = 1
receipt = call("/studio/deliver", admin, delivery)
assert receipt["state"] == "done" and len(receipt["events"]) == 2
assert call("/studio/deliver", admin, delivery) == receipt
second = call("/studio/submit", sam, request)["job"]
call("/studio/vote", bob, {"job":second, "approved":True})
assert call("/studio/deliver", admin, {"job":second,"expected":0})["state"] == "blocked"
print("PASS connector registration, isolation, timeout, replay and calendar conflict")

auto = {"name": "calendar", "action": "enable", "version": 0}
call("/studio/schedule", sam, auto, 403)
call("/studio/schedule", admin, auto)
request["values"]["时段"] = "16:00-17:00"
third = call("/studio/submit", sam, request)["job"]
call("/studio/vote", bob, {"job": third, "approved": True})
for _ in range(40):
    panel = call("/studio", admin)
    record = next(r for r in panel["transfers"] if r["job"] == third)
    if record["state"] == "done":
        assert record["attempts"] == 1 and record["schedule"]["phase"] == "done"
        assert panel["scheduler"]["online"] and panel["scheduler"]["transport"] == "redis"
        break
    time.sleep(0.5)
else:
    raise AssertionError("named connector worker timed out")
call("/studio/schedule", admin, {**auto, "action": "disable", "version": 1})
print("PASS named automatic dispatch through Java, Redis and connector worker")

trace = next(t for t in panel["diagnostics"] if t["job"] == third)
assert trace["state"] == "已完成" and not trace["alert"]
assert any("领取" in step["label"] for step in trace["timeline"])
assert any("投递" in step["label"] and step["ms"] is not None for step in trace["timeline"])
assert not call("/studio", sam)["diagnostics"]
assert next(t for t in panel["diagnostics"] if t["job"] == second)["alert"] == "blocked"
print("PASS admin-only studio timeline, delivery duration and conflict diagnosis")

call("/operations/impact", sam, status=403)
impact = call("/operations/impact", admin)["departments"][0]["months"][1]
assert impact["delivery"]["automatic"] >= 1
assert impact["delivery"]["human"] >= 2
assert "confirmed" in impact and isinstance(impact["models"], list)
print("PASS department impact through Java with automatic and manual delivery evidence")
