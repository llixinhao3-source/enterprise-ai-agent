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



SCHEMA = """
    CREATE TABLE IF NOT EXISTS notes(body TEXT);
    CREATE TABLE IF NOT EXISTS tickets(body TEXT);
"""
