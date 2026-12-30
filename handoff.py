"""One frozen work packet per active job. A device may prepare, never approve."""

import hashlib
import json
import os
import secrets
import time
import uuid

import governance

SCHEMA = """
CREATE TABLE IF NOT EXISTS device_pairs(run TEXT PRIMARY KEY,primary_name TEXT,backup TEXT,available REAL);
CREATE TABLE IF NOT EXISTS packets(
 job INTEGER PRIMARY KEY, revision INTEGER, run TEXT UNIQUE, target TEXT, device TEXT,
 fingerprint TEXT, phase TEXT, fence INTEGER DEFAULT 0, lease TEXT, expires REAL,
 manifest TEXT, checkpoint TEXT);
CREATE TABLE IF NOT EXISTS packet_history(job INTEGER,revision INTEGER,run TEXT,
 fingerprint TEXT,target TEXT,device TEXT,PRIMARY KEY(job,revision));
"""
TTL = 60
PROTOCOL = "execution/1"


def packet(db, job):
    cur = db.execute("SELECT * FROM packets WHERE job=?", (job,))
    row = cur.fetchone()
    if not row:
        return None
    result = dict(zip([k[0] for k in cur.description], row, strict=True))
    pair = db.execute(
        "SELECT primary_name,backup,available FROM device_pairs WHERE run=?",
        (result["run"],),
    ).fetchone()
    result["primary"], result["backup"], result["available"] = pair or (
        result["device"],
        "",
        None,
    )
    return result


def view(p):
    if not p:
        return None
    return {
        "protocol": PROTOCOL,
        **{
            k: p[k]
            for k in (
                "job",
                "revision",
                "target",
                "device",
                "primary",
                "backup",
                "available",
                "fingerprint",
                "phase",
                "fence",
                "expires",
                "checkpoint",
            )
        },
        "manifest": json.loads(p["manifest"]) if p["manifest"] else None,
    }


def snapshot(db, job):
    row = db.execute(
        """SELECT j.body,j.action,p.scenario,p.steps,u.owner,u.required,c.payload
        FROM jobs j JOIN plans p ON p.job=j.id JOIN custody u ON u.job=j.id
        JOIN context c ON c.job=j.id WHERE j.id=?""",
        (job,),
    ).fetchone()
    if not row:
        raise ValueError("找不到可冻结的业务计划")
    return hashlib.sha256(
        json.dumps(row, ensure_ascii=False).encode()
    ).hexdigest(), json.loads(row[3])


def verify(db, p):
    fingerprint, steps = snapshot(db, p["job"])
    if p["fingerprint"] != fingerprint:
        raise ValueError("任务内容已变化，停止执行")
    return steps


def owner(db, job):
    info = governance.snapshot(db, job)
    if not info["compatible"] or governance.owner() != info["owner"]:
        raise ValueError("仅原提交人可分配执行端")
    return info


def device_key(device, key):
    try:
        config = json.loads(os.getenv("EXECUTION_DEVICES") or "{}")
        if (
            not isinstance(config, dict)
            or not all(
                isinstance(v, str) and v.isascii() and len(v) >= 16 and v.strip() == v
                for v in config.values()
            )
            or len(set(config.values())) != len(config)
        ):
            raise ValueError()
    except ValueError as exc:
        raise ValueError("请检查执行端登记配置") from exc
    if (
        not device
        or device not in config
        or (
            key is not None
            and (not key.isascii() or not secrets.compare_digest(config[device], key))
        )
    ):
        raise ValueError("设备未登记或凭据不匹配")


def start(db, job, target, device, expected, backup=""):
    from execution_graph import advance, prepare

    if target == "desktop":
        device_key(device, None)
        if backup:
            if device == backup:
                raise ValueError("备用设备须与主设备不同")
            device_key(backup, None)
    elif device or backup:
        raise ValueError("服务器任务不指定桌面设备")
    prepare(db)
    with db:
        db.execute("BEGIN IMMEDIATE")
        info = owner(db, job)
        old = packet(db, job)
        if (
            old
            and (target, device, backup)
            == (old["target"], old["primary"], old["backup"])
            and expected in (old["revision"] - 1, old["revision"])
        ):
            verify(db, old)
            return view(old)
        if expected != (old["revision"] if old else 0):
            raise ValueError("执行版本已变化")
        if old and (old["phase"] != "prepare" or (old["expires"] or 0) > time.time()):
            raise ValueError("有效租约或已接收清单不可改派")
        status = db.execute("SELECT status FROM jobs WHERE id=?", (job,)).fetchone()
        if not status or status[0] != "pending" or info["approved"]:
            raise ValueError("仅限未表决的待审批任务")
        finger, steps = snapshot(db, job)
        if old:
            verify(db, old)
        run = uuid.uuid4().hex
        db.execute(
            "INSERT OR REPLACE INTO packets(job,revision,run,target,device,fingerprint,phase) VALUES(?,?,?,?,?,?,'prepare')",
            (job, expected + 1, run, target, device, finger),
        )
        db.execute(
            "INSERT INTO packet_history VALUES(?,?,?,?,?,?)",
            (job, expected + 1, run, finger, target, device),
        )
        if backup:
            db.execute(
                "INSERT INTO device_pairs VALUES(?,?,?,?)",
                (run, device, backup, time.time() + TTL),
            )
        governance.log(db, "packet_frozen", job, target=target, revision=expected + 1)
        p = packet(db, job)
        advance(db, p, "start")
        if target == "server":
            claim = _claim(db, p, steps)
            _complete(db, packet(db, job), manifest(claim["steps"]))
        return view(packet(db, job))


def manifest(steps):
    return {"actions": [name for name, _ in steps], "units": sum(n for _, n in steps)}


def _claim(db, p, steps):
    if p["phase"] != "prepare" or (p["expires"] or 0) > time.time():
        raise ValueError("任务不可领取或已有有效租约")
    lease = secrets.token_hex(24)
    db.execute(
        "UPDATE packets SET fence=fence+1,lease=?,expires=? WHERE job=?",
        (hashlib.sha256(lease.encode()).hexdigest(), time.time() + TTL, p["job"]),
    )
    governance.log(
        db, "packet_claimed", p["job"], revision=p["revision"], fence=p["fence"] + 1
    )
    return {**view(packet(db, p["job"])), "lease": lease, "steps": steps}


def _complete(db, p, result):
    from execution_graph import advance

    if result != manifest(verify(db, p)):
        raise ValueError("清单与冻结计划不符")
    db.execute(
        "UPDATE packets SET manifest=?,expires=NULL WHERE job=?",
        (json.dumps(result), p["job"]),
    )
    advance(db, p, "prepared")
    governance.log(db, "packet_ready", p["job"], revision=p["revision"])


def desktop(db, job, body, key):
    with db:
        db.execute("BEGIN IMMEDIATE")
        owner(db, job)
        p = packet(db, job)
        if (
            not p
            or p["target"] != "desktop"
            or p["revision"] != body.revision
            or body.device not in (p["primary"], p["backup"])
        ):
            raise ValueError("设备或执行版本已变化")
        device_key(body.device, key)
        steps = verify(db, p)
        if body.action == "claim":
            if body.device == p["backup"] and time.time() < p["available"]:
                raise ValueError("尚未进入备用接管时间")
            if body.device != p["device"]:
                db.execute(
                    "UPDATE packets SET device=? WHERE job=?", (body.device, job)
                )
                governance.log(db, "device_switch", job, device=body.device)
            return _claim(db, p, steps)
        if body.device != p["device"]:
            raise ValueError("设备已变化")
        if p["fence"] != body.fence or not secrets.compare_digest(
            p["lease"] or "", hashlib.sha256(body.lease.encode()).hexdigest()
        ):
            raise ValueError("无效租约")
        result = body.manifest.model_dump()
        if p["manifest"]:
            if result != json.loads(p["manifest"]):
                raise ValueError("回执冲突")
            return view(p)
        if p["phase"] != "prepare" or (p["expires"] or 0) <= time.time():
            raise ValueError("租约已失效")
        _complete(db, p, result)
        return view(packet(db, job))


def guard(db, job, revision, checkpoint):
    p = packet(db, job)
    if (revision, checkpoint) != (
        (p["revision"], p["checkpoint"]) if p else (None, None)
    ):
        raise ValueError("执行版本或断点已变化，请刷新任务")
    if p:
        verify(db, p)
    return p


def resume(db, p, event):
    from execution_graph import advance

    verify(db, p)
    return advance(db, p, event)
