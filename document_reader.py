"""Subprocess reader for bounded office documents. Only text leaves this process."""

import base64
import json
import sys
import unicodedata
from io import BytesIO
from zipfile import ZipFile


class InvalidDocument(ValueError):
    pass


def extract(raw, ext):
    lines = []

    def add(loc, text):
        text = text.strip()
        if not text:
            return
        if len(text) > 600 or len(lines) >= 160 or any(ord(c) < 32 for c in text):
            raise InvalidDocument(
                "每份最多 160 条，每条 600 字，请拆分长文档或多行单元格"
            )
        lines.append([loc, text])

    def table(rows, prefix):
        headers = []
        for i, row in enumerate(rows, 1):
            cells = [str(v).strip() if v is not None else "" for v in row]
            if not any(cells):
                continue
            for cell in cells:
                if any(c in unicodedata.normalize("NFKC", cell) for c in "|;") or (
                    not headers and ":" in unicodedata.normalize("NFKC", cell)
                ):
                    raise InvalidDocument("表格内容含字段分隔符，请整理后重试")
            if not headers:
                while cells and not cells[-1]:
                    cells.pop()
                headers = cells
                if not all(headers) or len(set(headers)) != len(headers):
                    raise InvalidDocument("表头为空或重复")
                continue
            if any(cells[len(headers) :]):
                raise InvalidDocument("有数据列缺少表头")
            add(
                f"{prefix}第{i}行",
                " | ".join(f"{h}: {v}" for h, v in zip(headers, cells, strict=False)),
            )

    if ext in ("xlsx", "docx"):
        with ZipFile(BytesIO(raw)) as z:
            if (
                len(z.infolist()) > 256
                or sum(i.file_size for i in z.infolist()) > 8 * 1024**2
            ):
                raise InvalidDocument("解压内容过大")
            if any(n.lower().endswith("vbaproject.bin") for n in z.namelist()):
                raise InvalidDocument("不支持宏文件")
    if ext == "xlsx":
        from openpyxl import load_workbook

        book = load_workbook(
            BytesIO(raw), read_only=True, data_only=False, keep_links=False
        )
        try:
            if len(book.worksheets) > 8:
                raise InvalidDocument("工作表最多 8 张")
            for sheet in book.worksheets:
                if sheet.sheet_state != "visible":
                    raise InvalidDocument("请移除隐藏工作表后再导入")
                sheet.reset_dimensions()
                rows = []
                for i, row in enumerate(sheet.rows, 1):
                    if i > 200 or len(row) > 24:
                        raise InvalidDocument("工作表最多 200 行、24 列")
                    if any(c.data_type in ("f", "e") for c in row):
                        raise InvalidDocument("请将公式或错误单元格核对后转为值")
                    rows.append([c.value for c in row])
                table(rows, sheet.title + " · ")
        finally:
            book.close()
    elif ext == "docx":
        from docx import Document

        doc = Document(BytesIO(raw))
        for i, p in enumerate(doc.paragraphs, 1):
            for line in p.text.splitlines():
                add(f"第{i}段", line)
        for n, t in enumerate(doc.tables, 1):
            table(([c.text for c in row.cells] for row in t.rows), f"表{n} · ")
    elif ext == "pdf":
        from pypdf import PdfReader

        pdf = PdfReader(BytesIO(raw))
        if pdf.is_encrypted or len(pdf.pages) > 15:
            raise InvalidDocument("只支持未加密且最多 15 页的 PDF")
        for i, page in enumerate(pdf.pages, 1):
            text = page.extract_text() or ""
            if not text.strip():
                raise InvalidDocument(f"第{i}页无可提取文本，请先完成 OCR 或移除空白页")
            for j, line in enumerate(text.splitlines(), 1):
                add(f"第{i}页 · 第{j}行", line)
    else:
        raise InvalidDocument("仅支持 XLSX、DOCX、PDF")
    if not lines or len(json.dumps(lines, ensure_ascii=False).encode()) > 65536:
        raise InvalidDocument("未提取到正文或正文超过 64 KiB")
    return lines


if __name__ == "__main__":
    if sys.platform.startswith("linux"):
        import resource

        resource.setrlimit(resource.RLIMIT_AS, (768 * 1024**2,) * 2)
        resource.setrlimit(resource.RLIMIT_CPU, (10, 10))
    try:
        output = [
            extract(base64.b64decode(b, validate=True), ext)
            for ext, b in json.load(sys.stdin)
        ]
        print(json.dumps(output, ensure_ascii=False))
    except InvalidDocument as exc:
        print(json.dumps({"error": str(exc)}))
