from .registry import tool


@tool(
    "shipment",
    "登记待复核的运输异常",
    "CREATE TABLE IF NOT EXISTS shipments(body TEXT);",
)
def shipment(db, text):
    return db.execute("INSERT INTO shipments(body) VALUES (?)", (text,)).lastrowid
