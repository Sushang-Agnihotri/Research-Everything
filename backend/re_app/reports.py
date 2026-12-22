"""Turn a job result into Markdown, HTML, DOCX, PDF, XLSX, CSV or JSON."""
import csv
import html
import io
import json
import os
import re
from pathlib import Path

from . import db

FORMATS = {"md": "text/markdown", "html": "text/html", "pdf": "application/pdf", "json": "application/json", "csv": "text/csv",
           "docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
           "xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"}
CTRL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def clean(v) -> str:
    return CTRL.sub(" ", "" if v is None else "; ".join(map(str, v)) if isinstance(v, list) else str(v))


def cell(v) -> str:
    """Stop spreadsheet formula injection from scraped text."""
    s = clean(v)
    if s[:1] in ("=", "@", "\t", "\r") or (s[:1] in "+-" and not re.fullmatch(r"[+-][\d\s().-]*", s)):
        return "'" + s
    return s[:32000]


def blocks(title, r):
    """Format-neutral document: ('h1'|'h2'|'p'|'li', text) or ('table', columns, rows)."""
    yield "h1", title
    yield "p", f"{db.settings()['report_brand']} - researched {r.get('date', '')}"
    yield "h2", "Executive summary"
    for line in (r.get("summary") or "Not found.").split("\n"):
        if line.strip():
            yield "p", line
    if r.get("method"):
        yield "h2", "Research methodology"
        for m in r["method"]:
            yield "li", m
    if r.get("findings"):
        yield "h2", "Key findings"
        for f in r["findings"]:
            nums = [str(i) for i, s in enumerate(r.get("sources", []), 1) if s["url"] in f["sources"]]
            ref = f" [{', '.join(nums)}]" if nums else (f" ({'; '.join(f['sources'])})" if f["sources"] else "")
            yield "li", f"{f['text']}{ref} - {f['confidence']}"
    for t in r.get("tables", []):
        if t["rows"] and t["name"] != "Sources":
            yield "h2", t["name"]
            yield "table", t["columns"], [[clean(row.get(c)) for c in t["columns"]] for row in t["rows"]]
    if r.get("bibliography"):
        yield "h2", "Bibliography"
        for b in r["bibliography"]:
            yield "li", b
    yield "h2", "Limitations"
    for item in r.get("limitations") or ["Sources may be incomplete or out of date."]:
        yield "li", item
    yield "h2", "Sources"
    for i, s in enumerate(r.get("sources", []), 1):
        yield "p", f"[{i}] {s['title']} - {s['url']} (accessed {s.get('accessed', '')})"
    yield "h2", "Conclusions"
    supported = sum(f["confidence"] != "Unverified" for f in r.get("findings", []))
    rows = sum(len(t["rows"]) for t in r.get("tables", []) if t["name"] != "Sources")
    yield "p", (f"{supported} supported finding(s) and {rows} data row(s) from {len(r.get('sources', []))} source(s). "
                "Check the limitations and original sources before acting on this report.")


def _md(v: str) -> str:
    """Scraped text must stay text: no raw HTML, links, code or table breaks."""
    v = re.sub(r"[\r\n\v\f\x1c-\x1e\x85\u2028\u2029]+", " ", v.replace("&", "&amp;").replace("<", "&lt;"))
    return re.sub(r"([\\\[\]`|!])", r"\\\1", v)  # backslash in the same pass, so it cannot undo an escape


def to_md(title, r):
    out = []
    for b in blocks(title, r):
        if b[0] == "table":
            out += ["| " + " | ".join(map(_md, b[1])) + " |", "|" + "---|" * len(b[1])]
            out += ["| " + " | ".join(map(_md, row)) + " |" for row in b[2]] + [""]
        else:
            prefix = {"h1": "# ", "h2": "## ", "li": "- ", "p": ""}[b[0]]
            out.append(prefix + _md(b[1]) + ("" if b[0] == "li" else "\n"))
    return "\n".join(out).encode()


def to_html(title, r):
    e = html.escape
    link = lambda s: re.sub(r"(https?://[^\s<>&\"']+(?:&amp;[^\s<>\"']+)*)", r'<a href="\1" rel="noopener noreferrer">\1</a>', e(s))
    body = []
    for b in blocks(title, r):
        if b[0] == "table":
            head = "".join(f"<th>{e(c)}</th>" for c in b[1])
            rows = "".join("<tr>" + "".join(f"<td>{link(v)}</td>" for v in row) + "</tr>" for row in b[2])
            body.append(f"<div class='w'><table><tr>{head}</tr>{rows}</table></div>")
        elif b[0] == "li":
            body.append(f"<p class='li'>• {link(b[1])}</p>")
        else:
            body.append(f"<{b[0]}>{link(b[1])}</{b[0]}>")
    return (f"<!doctype html><meta charset='utf-8'><meta name='viewport' content='width=device-width'><title>{e(title)}</title>"
            "<style>body{font:15px/1.6 system-ui,sans-serif;max-width:900px;margin:40px auto;padding:0 20px;color:#1c2330}"
            "h2{border-bottom:2px solid #0f766e;padding-bottom:4px;margin-top:32px}.w{overflow-x:auto}table{border-collapse:collapse;font-size:13px}"
            "td,th{border:1px solid #d6dbe1;padding:6px 8px;text-align:left;vertical-align:top}th{background:#f1f5f4}.li{margin:4px 0 4px 12px}"
            "a{color:#0f766e;word-break:break-all}</style>" + "".join(body)).encode()


def to_docx(title, r):
    from docx import Document
    from docx.enum.section import WD_ORIENT

    d = Document()
    if any(len(t["columns"]) > 5 for t in r.get("tables", [])):
        s = d.sections[0]
        s.orientation, s.page_width, s.page_height = WD_ORIENT.LANDSCAPE, s.page_height, s.page_width
    for b in blocks(title, r):
        if b[0] == "table":
            t = d.add_table(rows=1, cols=len(b[1]))
            t.style = "Light Grid Accent 1"
            for i, c in enumerate(b[1]):
                t.rows[0].cells[i].text = clean(c)
            for row in b[2][:2000]:
                for c, v in zip(t.add_row().cells, row):
                    c.text = v[:1000]
        elif b[0] in ("h1", "h2"):
            d.add_heading(clean(b[1]), int(b[0][1]))
        else:
            d.add_paragraph(clean(b[1]), style="List Bullet" if b[0] == "li" else None)
    buf = io.BytesIO()
    d.save(buf)
    return buf.getvalue()


def _fonts():
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    from reportlab.pdfbase.ttfonts import TTFont

    pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
    windows = Path(os.getenv("WINDIR", r"C:\Windows")) / "Fonts"
    for regular, bold in ((windows / "Nirmala.ttf", windows / "NirmalaB.ttf"), (windows / "arial.ttf", windows / "arialbd.ttf"),
                          (Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"), Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"))):
        if regular.exists() and bold.exists():
            pdfmetrics.registerFont(TTFont("Body", str(regular)))
            pdfmetrics.registerFont(TTFont("BodyBold", str(bold)))
            return "Body", "BodyBold"
    return "Helvetica", "Helvetica-Bold"


def to_pdf(title, r):
    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.platypus import LongTable, Paragraph, SimpleDocTemplate, TableStyle

    font, bold = _fonts()
    wide = any(len(t["columns"]) > 4 for t in r.get("tables", []))
    size = landscape(A4) if wide else A4
    styles = {"h1": ParagraphStyle("h1", fontName=bold, fontSize=18, leading=23, spaceAfter=8),
              "h2": ParagraphStyle("h2", fontName=bold, fontSize=13, leading=17, spaceBefore=12, spaceAfter=6, textColor=colors.HexColor("#0f766e")),
              "p": ParagraphStyle("p", fontName=font, fontSize=10, leading=14, spaceAfter=4),
              "li": ParagraphStyle("li", fontName=font, fontSize=10, leading=14, leftIndent=12, bulletIndent=2, spaceAfter=3),
              "td": ParagraphStyle("td", fontName=font, fontSize=7.5, leading=9.5)}

    def para(text, style, **kw):
        t = html.escape(clean(text), quote=False)
        t = re.sub(r"([　-鿿가-힯＀-￯]+)", r'<font face="STSong-Light">\1</font>', t)
        return Paragraph(t, styles[style], **kw)

    story = []
    width = size[0] - 72
    for b in blocks(title, r):
        if b[0] == "table":
            cols = b[1][:9]
            data = [[para(c, "td") for c in cols]] + [[para(v[:400], "td") for v in row[:9]] for row in b[2][:1000]]
            t = LongTable(data, colWidths=[width / len(cols)] * len(cols), repeatRows=1, splitInRow=1)
            t.setStyle(TableStyle([("GRID", (0, 0), (-1, -1), 0.4, colors.HexColor("#cbd5d1")),
                                   ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e6f2f0")), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
            story.append(t)
        else:
            story.append(para(b[1], b[0], **({"bulletText": "•"} if b[0] == "li" else {})))
    buf = io.BytesIO()
    SimpleDocTemplate(buf, pagesize=size, leftMargin=36, rightMargin=36, topMargin=36, bottomMargin=36, title=clean(title)).build(story)
    return buf.getvalue()


def to_xlsx(title, r):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill

    wb = Workbook()
    wb.remove(wb.active)

    def sheet(name, columns, rows):
        base = re.sub(r"[\[\]:*?/\\]", " ", name)[:28] or "Sheet"
        ws = wb.create_sheet(base if base not in wb.sheetnames else f"{base[:25]} {len(wb.sheetnames)}")
        ws.append([cell(c) for c in columns])
        for row in rows:
            ws.append([cell(v) for v in row])
        for c in ws[1]:
            c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="0F766E")
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions
        for i, col in enumerate(ws.iter_cols(max_row=50), 1):
            ws.column_dimensions[col[0].column_letter].width = min(60, max(10, max(len(str(c.value or "")) for c in col) + 2))
        for row in ws.iter_rows(min_row=2):
            for c in row:
                c.alignment = Alignment(vertical="top")

    for t in r.get("tables", []):
        extra = [] if "url" in t["columns"] else ["source"]
        sheet(t["name"], t["columns"] + extra, [[row.get(c) for c in t["columns"]] + ([row.get("_source", "")] if extra else []) for row in t["rows"]])
    if r.get("findings"):
        sheet("Findings", ["finding", "confidence", "sources"], [[f["text"], f["confidence"], f["sources"]] for f in r["findings"]])
    sheet("About", ["item", "value"], [["Title", title], ["Date", r.get("date")], ["Summary", r.get("summary")]] +
          [["Limitation", x] for x in r.get("limitations", [])])
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def to_csv(title, r):
    buf = io.StringIO()
    w = csv.writer(buf)
    tables = [t for t in r.get("tables", []) if t["rows"] and t["name"] != "Sources"]
    if tables:
        t = tables[0]
        extra = [] if "url" in t["columns"] else ["source"]
        w.writerow([cell(c) for c in t["columns"] + extra])
        for row in t["rows"]:
            w.writerow([cell(row.get(c)) for c in t["columns"]] + ([cell(row.get("_source"))] if extra else []))
    else:
        w.writerow(["finding", "confidence", "sources"])
        for f in r.get("findings", []):
            w.writerow([cell(f["text"]), f["confidence"], cell(f["sources"])])
    return ("﻿" + buf.getvalue()).encode()


def export(fmt, title, result) -> bytes:
    if fmt == "json":
        return json.dumps({"title": title, **result}, indent=2, ensure_ascii=False).encode()
    fn = {"md": to_md, "html": to_html, "docx": to_docx, "pdf": to_pdf, "xlsx": to_xlsx, "csv": to_csv}[fmt]
    return fn(title, result)
