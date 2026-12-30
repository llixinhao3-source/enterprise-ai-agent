"""Read-only answers with scoped source references. No business actions or prompt execution."""

import json
import os
import re
import sys
import uuid
from pathlib import Path

import data_center
import evidence
import governance

ROOT = Path(__file__).resolve().parent
RULES = json.loads((ROOT / "business/library.json").read_text())
SCHEMA = (
    data_center.SCHEMA
    + """
CREATE TABLE IF NOT EXISTS library_sources(
 id TEXT PRIMARY KEY,scene TEXT,owner TEXT,title TEXT,body TEXT);
CREATE INDEX IF NOT EXISTS library_scope ON library_sources(scene,owner);
CREATE TABLE IF NOT EXISTS library_turns(
 id INTEGER PRIMARY KEY AUTOINCREMENT,scene TEXT,owner TEXT,question TEXT,refs TEXT);
CREATE INDEX IF NOT EXISTS library_thread ON library_turns(scene,owner,id);
"""
)


def member():
    name, role = governance.identity.get()
    return name or ("@demo" if role == "demo" else None)


def documents(db, scene):
    if scene not in evidence.DOCS:
        raise ValueError("未知业务场景")
    docs = {}

    def add(key, title, kind, body):
        for i, line in enumerate(body.splitlines(), 1):
            if line.strip():
                ref = f"{key}:{i}"
                docs[ref] = {
                    "id": ref,
                    "source": key,
                    "title": title,
                    "kind": kind,
                    "line": i,
                    "text": line.strip(),
                }

    for key, _, text in evidence.DOCS[scene]:
        add(key, key, "builtin", text)
    for key, owner, title, body in db.execute(
        "SELECT id,owner,title,body FROM library_sources WHERE scene=? AND (owner='' OR owner=?) ORDER BY rowid DESC",
        (scene, member()),
    ):
        add(key, title, "personal" if owner else "department", body)
    if scene in data_center.RULES:
        files = data_center.current(db, scene)
        report = data_center.report(scene, files)
        labels = {
            "invalid": "无效",
            "single": "单一来源",
            "verified": "数值一致",
            "conflict": "冲突",
        }
        statuses = {row["key"]: labels[row["status"]] for row in report["rows"]}
        for f in files.values():
            body = []
            for loc, text in f["lines"]:
                pair = data_center.fields(text, data_center.rule(scene))
                status = statuses[pair[0]] if pair else "未核对"
                body.append(f"【{status}】{loc} · {text}")
            add(
                "file-" + f["id"],
                f["name"] + " v" + str(f["rev"]),
                "file",
                "\n".join(body),
            )
    return docs


def snapshot(db, scene):
    docs = documents(db, scene)
    items = {}
    for d in docs.values():
        items[d["source"]] = {k: d[k] for k in ("title", "kind", "source")}
    turns = []
    for seq, q, refs in db.execute(
        "SELECT id,question,refs FROM library_turns WHERE scene=? AND owner=? ORDER BY id",
        (scene, member()),
    ):
        keys = json.loads(refs)
        turns.append(
            {
                "id": seq,
                "question": q,
                "citations": [docs[k] for k in keys if k in docs],
                "removed": any(k not in docs for k in keys),
            }
        )
    return {
        "sources": list(items.values()),
        "history": turns,
        "personal": bool(member()),
        "shared": member() == "@demo",
    }


def store(db, scene, title, body, department):
    title = title.strip()
    owner = "" if department else member()
    if not department and not owner:
        raise ValueError("个人备忘需要具名成员")
    if (
        scene not in evidence.DOCS
        or not title
        or not body.strip()
        or any(ord(c) < 32 and c not in "\r\n\t" for c in body)
    ):
        raise ValueError("请提供有效标题和纯文本")
    lines = body.splitlines()
    if len(body.encode()) > 16384 or len(lines) > 128 or max(map(len, lines)) > 600:
        raise ValueError("每份资料上限 16 KiB、128 行，每行最多 600 字")
    key = uuid.uuid4().hex
    with db:
        db.execute("BEGIN IMMEDIATE")
        if (
            db.execute(
                "SELECT count(*) FROM library_sources WHERE scene=? AND owner=?",
                (scene, owner),
            ).fetchone()[0]
            >= 20
        ):
            raise ValueError("当前范围已满 20 份资料，请先移除旧资料")
        db.execute(
            "INSERT INTO library_sources VALUES(?,?,?,?,?)",
            (key, scene, owner, title, body),
        )
        governance.log(
            db, "source_added", scene=scene, source=key, department=department
        )
    return {"id": key}


def remove(db, scene, key, department):
    with db:
        db.execute("BEGIN IMMEDIATE")
        if not db.execute(
            "DELETE FROM library_sources WHERE scene=? AND id=? AND owner=?",
            (scene, key, "" if department else member()),
        ).rowcount:
            raise ValueError("找不到可删除的资料")
        governance.log(db, "source_removed", scene=scene, source=key)


def clear(db, scene):
    with db:
        db.execute(
            "DELETE FROM library_turns WHERE scene=? AND owner=?", (scene, member())
        )


def terms(text):
    for word in RULES["ignore"]:
        text = text.replace(word, " ")
    result = set()
    for w in re.findall("[一-鿿]+|[a-z0-9]+", text.lower()):
        if w.isascii():
            result.add(w)
        else:
            result.update(w[i : i + 2] for i in range(len(w) - 1))
    return result


def rerank(query, hits):
    if not hits or os.getenv("KNOWLEDGE_SEARCH") != "hybrid":
        return hits
    location = ROOT.parent / "enterprise-rag-eval"
    if not (location / "rag.py").is_file():
        raise ValueError("未找到相邻的 enterprise-rag-eval 仓库")
    if str(location) not in sys.path:
        sys.path.insert(0, str(location))
    try:
        import rag
    except ImportError as exc:
        raise ValueError("请安装 RAG 项目的检索依赖") from exc
    index = rag.Index(":memory:")
    try:
        index.build([{"id": d["id"], "text": d["text"], "url": d["id"]} for d in hits])
        ordered = index.search(query)["rerank"]
        keyed = {d["id"]: d for d in hits}
        return [keyed[d["id"]] for d in ordered]
    finally:
        index.db.close()


def find(docs, question, previous):
    follow = question.startswith(tuple(RULES["follow"]))
    prior = {d["source"] for d in previous}
    if follow and not prior:
        return []
    fields = [
        name
        for name, words in RULES["fields"].items()
        if any(w in question for w in words)
    ]
    tokens = terms(question)
    numbers = set(re.findall(r"\d+", question))
    candidates = []
    for d in docs.values():
        if follow and d["source"] not in prior:
            continue
        text = d["text"]
        if fields and not all(k in text for k in fields):
            continue
        if not numbers.issubset(re.findall(r"\d+", text)):
            continue
        common = tokens & terms(text)
        if not common and not (fields and follow):
            continue
        if not follow and len(common) / max(1, len(tokens)) < 0.28:
            continue
        candidates.append((len(common), d))
    candidates.sort(key=lambda pair: -pair[0])
    if not candidates:
        return []
    hits = [d for score, d in candidates if score == candidates[0][0]][:20]
    return rerank(question, hits)[:3]


def ask(db, scene, question, expected):
    question = question.strip()
    if not question:
        raise ValueError("请输入问题")
    data = snapshot(db, scene)
    turns = data["history"]
    last = turns[-1] if turns else {"id": 0, "citations": []}
    if expected != last["id"]:
        raise ValueError("会话已更新，请刷新")
    docs = documents(db, scene)
    hits = find(docs, question, last["citations"])
    with db:
        db.execute("BEGIN IMMEDIATE")
        if documents(db, scene) != docs:
            raise ValueError("资料已更新，请重试")
        who = member()
        if who:
            current = db.execute(
                "SELECT coalesce(max(id),0) FROM library_turns WHERE scene=? AND owner=?",
                (scene, who),
            ).fetchone()[0]
            if expected != current:
                raise ValueError("会话已更新，请刷新")
            db.execute(
                "INSERT INTO library_turns(scene,owner,question,refs) VALUES(?,?,?,?)",
                (scene, who, question, json.dumps([d["id"] for d in hits])),
            )
            db.execute(
                "DELETE FROM library_turns WHERE scene=? AND owner=? AND id NOT IN (SELECT id FROM library_turns WHERE scene=? AND owner=? ORDER BY id DESC LIMIT 10)",
                (scene, who, scene, who),
            )
        return {
            "citations": hits,
            "follow": question.startswith(tuple(RULES["follow"])),
            "history": snapshot(db, scene)["history"],
        }
