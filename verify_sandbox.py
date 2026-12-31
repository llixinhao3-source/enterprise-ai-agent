"""Linux integration check. Build the production image first. No test hooks in it."""

import json
import os
import subprocess
import uuid
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

import governance
import runtime
import sandbox
import tool_gateway
import workflows


def docker(*args, data=None):
    return subprocess.check_output(["docker", *args], input=data, timeout=45).decode().strip()


def verify(db):
    job = runtime.record(db, "模拟归档", "note", "pass",
                         ("operations", workflows.prepare("operations", "note", ["report"])))
    result = runtime.decide(db, job, True)
    assert result == {"note": 1, "report": {"tickets": 0, "notes": 1}}, result
    runs = governance.events(db, job)[0]["detail"]["sandbox"]
    assert len(runs) == 2 and all(r["state"] == "ok" and r["rss_kib"] > 0 for r in runs)
    assert runs[0]["run"] != runs[1]["run"]
    print("two isolated actions", runs)
    for run in runs:
        assert not docker("ps", "-aq", "--filter", "label="+sandbox.LABEL+"="+run["run"])

    # Inspect a real, deliberately slow fixture while the same launcher runs it.
    tag = "tool-fixture:" + uuid.uuid4().hex
    source = f'FROM {sandbox.IMAGE}\nENTRYPOINT ["python","-c","import time; time.sleep(30)"]\n'
    docker("build", "-q", "-t", tag, "-", data=source.encode())
    try:
        tool_gateway.save(db, "ticket", 0, None, 1, ["support"],
                          dict(timeout_ms=4000, submitters=None, reviewers=None))
        job = runtime.record(db, "模拟报修", "ticket", "pass",
                             ("support", workflows.prepare("support", "ticket", [])))
        with patch.object(sandbox, "IMAGE", tag), ThreadPoolExecutor(1) as pool:
            future = pool.submit(runtime.decide, db, job, True)
            import time
            deadline = time.monotonic() + 3
            while time.monotonic() < deadline:
                cid = docker("ps", "-q", "--filter", "ancestor="+tag)
                if cid:
                    break
                time.sleep(.05)
            assert cid, "fixture did not start"
            info = json.loads(docker("inspect", cid))[0]
            host = info["HostConfig"]
            assert host["NetworkMode"] == "none" and host["ReadonlyRootfs"]
            assert host["NanoCpus"] == 500000000 and host["Memory"] == 128 * 1024**2
            assert host["PidsLimit"] == 16 and not info["Mounts"]
            assert info["Config"]["User"] == "65534:65534"
            assert future.result(timeout=12) is None
        record = governance.events(db, job)[0]["detail"]["sandbox"][0]
        print("timeout", record)
        assert record["state"] == "timeout" and record["cleanup"] == "removed"
        assert not docker("ps", "-aq", "--filter", "id="+cid)
        assert not db.execute("SELECT 1 FROM tickets").fetchone()
        assert tool_gateway.policy(db, "ticket")["used"] == 0
        workflows.retry(db, job)
        assert db.execute("SELECT count(*) FROM tickets").fetchone()[0] == 1
        assert tool_gateway.policy(db, "ticket")["used"] == 1
    finally:
        for cid in docker("ps", "-aq", "--filter", "ancestor="+tag).split():
            docker("rm", "-f", cid)
        docker("image", "rm", tag)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Assertions required")
    os.environ["TOOL_EXECUTOR"] = "docker"
    with runtime.connect(":memory:") as db:
        verify(db)
