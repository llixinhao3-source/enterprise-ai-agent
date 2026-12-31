"""Business contract shared by the trusted committer and disposable worker."""

WRITES = {"ticket": "tickets", "note": "notes", "shipment": "shipments"}
COUNTERS = ("tickets", "notes")


def request(db, name, text):
    if name == "report":
        return {"tool": name, "counts": {
            table: db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
            for table in COUNTERS
        }}
    if name not in WRITES:
        raise ValueError("该工具尚无隔离执行协议")
    return {"tool": name, "body": text}


def commit(db, packet, response):
    # Only apply the approved input. Never execute returned SQL or identifiers.
    name = packet["tool"]
    if name == "report":
        if response != packet["counts"] or any(type(n) is not int for n in response.values()):
            raise ValueError("统计结果与授权快照不符")
        return response
    table = WRITES[name]
    if response != {"table": table, "body": packet["body"]}:
        raise ValueError("写入与授权不符")
    return db.execute(
        f"INSERT INTO {table}(body) VALUES (?)", (packet["body"],)
    ).lastrowid
