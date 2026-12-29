"""Local tool agents. All writes share a single SQLite transaction."""
import argparse
import json
import sqlite3
from urllib.request import Request, urlopen

TOOLS = {}


def tool(name, description):
    def register(fn):
        TOOLS[name] = (description, fn)
        return fn
    return register


@tool("ticket", "报修、故障或支持请求")
def ticket(db, text):
    return db.execute("INSERT INTO tickets(body) VALUES (?)", (text,)).lastrowid


@tool("note", "保存笔记或会议纪要")
def note(db, text):
    return db.execute("INSERT INTO notes(body) VALUES (?)", (text,)).lastrowid


@tool("report", "统计已保存的记录数量")
def report(db, text):
    return {table: db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
            for table in ("tickets", "notes")}


def connect(path):
    db = sqlite3.connect(path)
    db.executescript("""
    CREATE TABLE IF NOT EXISTS jobs(id INTEGER PRIMARY KEY, body TEXT, action TEXT,
      status TEXT, result TEXT, created DEFAULT CURRENT_TIMESTAMP);
    CREATE TABLE IF NOT EXISTS notes(body TEXT);
    CREATE TABLE IF NOT EXISTS tickets(body TEXT);
    CREATE TABLE IF NOT EXISTS events(job INTEGER, agent TEXT, detail TEXT,
      created DEFAULT CURRENT_TIMESTAMP);
    """)
    return db


def infer(model, prompt, choices):
    body = dict(model=model, prompt=prompt, stream=False,
                format={"type":"object","properties":{"decision":{"type":"string","enum":choices}},"required":["decision"]}, options={"temperature": 0})
    req = Request("http://127.0.0.1:11434/api/generate", json.dumps(body).encode(),
                  {"Content-Type": "application/json"})
    with urlopen(req, timeout=90) as response:
        value = json.loads(json.load(response)["response"])["decision"]
    if value not in choices:
        raise ValueError("Unexpected response")
    return value


def submit(db, text, model=None, action=None):
    if not text.strip() or len(text) > 4000:
        raise ValueError("Expected 1–4000 characters")
    catalog = str({k: v[0] for k, v in TOOLS.items()})
    if model:
        action = infer(model, f"按意图分类，只返回工具英文名称。示例：保存笔记选note，设备故障选ticket，统计选report。工具表{catalog} 请求 {text}",
                       list(TOOLS) + ["skip"])
    elif action not in TOOLS:
        raise ValueError("Choose a registered tool")
    verdict = "pass" if action in TOOLS else "hold"
    if model and verdict == "pass":
        verdict = infer(model, f"判断是否匹配，匹配输出pass，不匹配输出hold。工具 {action} 定义 {TOOLS[action][0]}。"
                        f"仅当符合以下请求且意图明确才选pass，否则hold。请求 {text}",
                        ["pass", "hold"])
    with db:
        job = db.execute("INSERT INTO jobs(body,action,status) VALUES (?,?,?)",
                         (text, action, "pending" if verdict == "pass" else "held")).lastrowid
        db.executemany("INSERT INTO events(job,agent,detail) VALUES (?,?,?)",
                       [(job, "planner", action), (job, "reviewer", verdict)])
    return job


def decide(db, job, approve):
    with db:
        db.execute("BEGIN IMMEDIATE")
        row = db.execute("SELECT body,action,status FROM jobs WHERE id=?", (job,)).fetchone()
        if not row or row[2] != "pending":
            raise ValueError("Not pending")
        text, action, _ = row
        result = TOOLS[action][1](db, text) if approve else None
        status = "done" if approve else "rejected"
        db.execute("UPDATE jobs SET status=?,result=? WHERE id=?",
                   (status, json.dumps(result), job))
        db.execute("INSERT INTO events(job,agent,detail) VALUES (?,?,?)",
                   (job, "executor", status))
        return result


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("cmd", choices=["submit", "list", "approve", "reject", "audit"])
    p.add_argument("value", nargs="?", default="")
    p.add_argument("--db", default="tasks.db")
    group = p.add_mutually_exclusive_group()
    group.add_argument("--tool", choices=TOOLS)
    group.add_argument("--model")
    a = p.parse_args()
    db = connect(a.db)
    if a.cmd == "submit":
        print(submit(db, a.value, a.model, a.tool))
    elif a.cmd in ("list", "audit"):
        for row in db.execute("SELECT * FROM jobs" if a.cmd == "list" else "SELECT * FROM events"):
            print(row)
    else:
        print(decide(db, int(a.value), a.cmd == "approve"))
