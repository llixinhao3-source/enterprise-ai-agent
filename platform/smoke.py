"""Exercise an isolated demo only. Publishes fictional documents and submits reviews."""

import json
import sys
import time
import uuid
from datetime import datetime, timedelta, timezone
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


def request(url, payload=None, status=200):
    req = Request(
        url,
        data=None if payload is None else json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        with urlopen(req, timeout=30) as result:
            assert result.status == status
            return json.load(result)
    except HTTPError as exc:
        if exc.code != status:
            raise
        return None


def wait(url):
    for _ in range(90):
        try:
            with urlopen(url, timeout=3) as result:
                return result.read().decode()
        except (URLError, TimeoutError, ConnectionError):
            time.sleep(1)
    raise RuntimeError("Service did not start")


def run(console, library):
    assert 'id="app"' in wait(console)
    wait(library + "/library/operations/files")
    api = console + "/reports"
    catalog = request(api + "/scenes")
    scenes = request(api + "/monthly-scenes")
    assert set(scenes) == {"training", "operations", "support", "logistics"}
    period = datetime.now(timezone(timedelta(hours=8))).strftime("%Y-%m")

    assert all(catalog[k] == v for k, v in scenes.items())
    for unsupported in catalog.keys() - scenes.keys():
        request(api, {"id": str(uuid.uuid4()), "scene": unsupported, "period": period, "source": "sample"}, 400)
    assert "dispatch" in request(api + "/resources")

    def job(scene, source, month=period):
        key = str(uuid.uuid4())
        body = {"id": key, "scene": scene, "period": month, "source": source}
        request(api, body, 202)
        assert request(api, body, 202)["id"] == key
        request(
            api, dict(body, period="2001-02" if month != "2001-02" else "2001-03"), 409
        )
        url = api + "/" + key
        for _ in range(120):
            report = request(url)
            if report["state"] in ("ready", "failed"):
                return url, report
            time.sleep(0.5)
        raise RuntimeError("Worker timed out")

    for scene in scenes:
        url, r = job(scene, "sample")
        assert r["state"] == "ready" and r["attempts"] == 1, r
        assert r["result"]["mom"] == "+25.00%" and r["result"]["yoy"] == "+100.00%"
        assert r["result"]["months"][0]["issues"] == 3
        request(url + "/review", {"decision": "returned", "note": " "}, 400)
        decision = "approved" if scene == "operations" else "returned"
        assert (
            request(url + "/review", {"decision": decision, "note": "模拟复核"})[
                "state"
            ]
            == decision
        )
        request(url + "/review", {"decision": "approved"}, 409)
    path = library + "/library/operations/files"
    files = request(path + "/examples?history=true")
    preview = request(path + "/preview", {"files": files})
    request(path + "/publish", {"files": files, "token": preview["token"]})
    _, empty = job("operations", "library", "2001-02")
    assert empty["state"] == "failed" and empty["attempts"] == 1
    _, published = job("operations", "library")
    assert (
        published["state"] == "ready"
        and published["result"]["months"][0]["amount"] == "100.00"
    )
    assert len(published["result"]["entries"]) == 4
    assert "fingerprint" not in str(published) and '"text"' not in json.dumps(published)
    print(
        "PASS four scenarios, idempotency, approval, return, duplicate review, empty month and published library"
    )


if __name__ == "__main__":
    run(*sys.argv[1:])
