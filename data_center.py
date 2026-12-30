"""Versioned, department-scoped extracted evidence. No uploaded binaries persist."""

import base64
import hashlib
import json
import re
import subprocess
import sys
import unicodedata
import uuid
from decimal import Decimal
from pathlib import Path

import governance

ROOT = Path(__file__).resolve().parent
RULES = json.loads((ROOT / "business/documents.json").read_text())
SCHEMA = """
CREATE TABLE IF NOT EXISTS document_versions(
 id TEXT PRIMARY KEY,scene TEXT,name TEXT,rev INTEGER,digest TEXT,body TEXT,
 UNIQUE(scene,name,rev));
"""
ACTIONS = {
    "conflict": "请经办人核对各份原件，确认差异后发布修订版。",
    "invalid": "请补齐编号或修正数值和单位。",
    "single": "请补充另一份独立来源的记录。",
    "unmatched": "请检查未匹配的正文，按字段模板整理。",
}


def rule(scene):
    if scene not in RULES:
        raise ValueError("暂无此场景的核对规则")
    return RULES[scene]


def normalize(text):
    return unicodedata.normalize("NFKC", text).strip()


def fields(line, r):
    values = {}
    for part in re.split(r"[|;]", normalize(line)):
        key, sep, value = part.partition(":")
        for kind in ("key", "value"):
            if sep and key.strip().lower() in r[kind]:
                values[kind] = value.strip() if kind not in values else ""
    if not values:
        return None
    key = values.get("key", "")
    raw = values.get("value", "")
    for prefix in r["prefix"]:
        if raw.startswith(prefix):
            raw = raw[len(prefix) :].strip()
            break
    raw = raw.removesuffix(r["unit"]).strip()
    if not re.fullmatch(r"[\w.-]{1,64}", key):
        key = ""
    number = None
    if re.fullmatch(
        r"(?:[0-9]{1,15}|[0-9]{1,3}(?:,[0-9]{3}){1,4})(?:\.[0-9]{1,2})?", raw
    ):
        d = Decimal(raw.replace(",", ""))
        if d >= r["min"] and -d.as_tuple().exponent <= r["digits"]:
            number = format(d, f".{r['digits']}f")
    return key, number


def current(db, scene):
    rule(scene)
    result = {}
    for id, name, rev, digest, body in db.execute(
        """SELECT id,name,rev,digest,body FROM document_versions a WHERE scene=? AND rev=(SELECT MAX(rev) FROM document_versions WHERE scene=a.scene AND name=a.name) ORDER BY name""",
        (scene,),
    ):
        result[name] = {
            "id": id, "name": name, "rev": rev, "digest": digest, "lines": json.loads(body)
        }
    return result


def report(scene, docs):
    r = rule(scene)
    groups = {}
    unmatched = []
    for name, f in docs.items():
        for loc, text in f["lines"]:
            ref = {"name": name, "rev": f["rev"], "location": loc, "text": text}
            pair = fields(text, r)
            if pair is None:
                unmatched.append(ref)
                continue
            key, value = pair
            groups.setdefault(key, []).append(dict(**ref, value=value))
    counts = {"verified": 0, "invalid": 0, "conflict": 0, "single": 0, "unmatched": len(unmatched)}
    rows = []
    total = Decimal(0)
    for key, refs in sorted(groups.items()):
        numbers = {x["value"] for x in refs}
        if not key or None in numbers:
            status = "invalid"
        elif len(numbers) > 1:
            status = "conflict"
        elif len({x["name"] for x in refs}) < 2:
            status = "single"
        else:
            status = "verified"
            total += Decimal(refs[0]["value"])
        counts[status] += 1
        rows.append({"key": key, "status": status, "evidence": refs})
    return {
        "key": r["key"][0],
        "metric": r["value"][0],
        "unit": r["unit"],
        "total": format(total, f".{r['digits']}f"),
        "counts": counts,
        "rows": rows,
        "unmatched": unmatched,
        "actions": {k: v for k, v in ACTIONS.items() if counts[k]},
    }


def view(db, scene, admin=False, docs=None):
    if docs is None:
        docs = current(db, scene)
    files = []
    for name, f in docs.items():
        history = []
        if admin:
            history = [
                {"id": i, "rev": v}
                for i, v in db.execute(
                    "SELECT id,rev FROM document_versions WHERE scene=? AND name=? AND rev<? ORDER BY rev DESC",
                    (scene, name, f["rev"]),
                )
            ]
        files.append({"name": name, "rev": f["rev"], "history": history})
    return {"scene": scene, "files": files, "report": report(scene, docs)}


def parse(files):
    batch = []
    names = {}
    for f in files:
        name = normalize(f.name)
        ext = name.split(".")[-1].lower()
        if (
            not name.isprintable()
            or "/" in name
            or "\\" in name
            or "." not in name
            or ext not in ("xlsx", "docx", "pdf")
            or name in names
        ):
            raise ValueError("请使用不重复的 XLSX、DOCX 或 PDF 文件名")
        try:
            raw = base64.b64decode(f.content, validate=True)
        except ValueError:
            raise ValueError("文件编码错误") from None
        if not 0 < len(raw) <= 1048576:
            raise ValueError("单份文件最多 1 MiB 且不能为空")
        names[name] = hashlib.sha256(raw).hexdigest()
        batch.append([ext, f.content])
    try:
        res = subprocess.run(
            [sys.executable, "-I", str(ROOT / "document_reader.py")],
            input=json.dumps(batch).encode(),
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=15,
            check=True,
        )
        lines = json.loads(res.stdout)
    except (subprocess.SubprocessError, ValueError, OSError):
        raise ValueError("文件解析超时或失败") from None
    if isinstance(lines, dict):
        raise ValueError(lines["error"])  # noqa: TRY004 - reader returned a user-facing error
    return {
        n: {"name": n, "digest": d, "lines": l}
        for (n, d), l in zip(names.items(), lines, strict=True)
    }


def validate(docs):
    if len(docs) > 12:
        raise ValueError("每个场景最多 12 份文件")
    if len({f["digest"] for f in docs.values()}) != len(docs):
        raise ValueError("相同文件不能作为两份依据")


def save(db, scene, f):
    id = uuid.uuid4().hex
    db.execute(
        "INSERT INTO document_versions VALUES(?,?,?,?,?,?)",
        (
            id,
            scene,
            f["name"],
            f["rev"],
            f["digest"],
            json.dumps(f["lines"], ensure_ascii=False),
        ),
    )
    governance.log(db, "document_published", scene=scene, source=id, revision=f["rev"])


def publish(db, scene, files, token=None):
    rule(scene)
    new = parse(files)
    db.execute("BEGIN IMMEDIATE" if token else "BEGIN")
    docs = current(db, scene)
    for name, f in new.items():
        f["rev"] = docs.get(name, {}).get("rev", 0) + 1
    before = [d["id"] for d in docs.values()]
    docs.update(new)
    validate(docs)
    stamp = hashlib.sha256(
        json.dumps([scene, rule(scene), before, new], sort_keys=True).encode()
    ).hexdigest()
    if token is None:
        return dict(**view(db, scene, docs=docs), token=stamp)
    if token != stamp:
        raise ValueError("文件或版本已变化，请重新预览")
    for f in new.values():
        save(db, scene, f)
    return view(db, scene, True)


def restore(db, scene, source, expected):
    db.execute("BEGIN IMMEDIATE")
    docs = current(db, scene)
    row = db.execute(
        "SELECT name,rev,digest,body FROM document_versions WHERE scene=? AND id=?",
        (scene, source),
    ).fetchone()
    if not row or docs[row[0]]["rev"] != expected or row[1] >= expected:
        raise ValueError("版本无效，请刷新后重试")
    name, _, digest, body = row
    docs[name] = {
        "name": name, "digest": digest, "rev": expected + 1, "lines": json.loads(body)
    }
    validate(docs)
    save(db, scene, docs[name])
    governance.log(db, "document_restored", scene=scene, source=source)
    return view(db, scene, True)
