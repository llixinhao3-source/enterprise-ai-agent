"""Generated examples use only fictional records."""

import base64
from io import BytesIO

from data_center import rule
from document_analysis import today


def samples(scene, history=False, as_of=None):
    from docx import Document
    from openpyxl import Workbook
    from reportlab.pdfgen.canvas import Canvas

    from monthly import shift

    r = rule(scene)
    files = []

    def add(name, write):
        buf = BytesIO()
        write(buf)
        files.append(
            {"name": name, "content": base64.b64encode(buf.getvalue()).decode()}
        )

    day = (as_of or today()).isoformat()
    book = Workbook()
    for row in [
        (r["key"][0], r["value"][0], "业务日期", "负责人"),
        ("Ａ０１", 100, day, "陈一"),
        ("A02", 20, day, "林二"),
        ("A03", 40, day, "林二"),
        ("A04", "待定", day, "陈一"),
    ]:
        book.active.append(row)
    past = []
    if history:
        for n, amount in [(-1, 80), (-2, 75), (-12, 50)]:
            month = shift(day[:7], n)
            past.append(("H" + month, amount, month + "-01", "陈一"))
            book.active.append(past[-1])
    add("示例台账.xlsx", book.save)
    key, value = r["key"][-1], r["value"][-1]
    doc = Document()
    doc.add_paragraph(f"{key}: A01 | {value}: 100")
    doc.add_paragraph(f"{key}: A02 | {value}: 30")
    for code, amount, when, _ in past:
        doc.add_paragraph(f"{key}: {code} | {value}: {amount} | date: {when}")
    add("示例说明.docx", doc.save)

    def pdf(buf):
        c = Canvas(buf, invariant=1)
        c.drawString(48, 750, f"{key}: A01 | {value}: 100")
        c.save()

    add("示例回执.pdf", pdf)
    return files
