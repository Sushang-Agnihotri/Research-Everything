"""Read uploaded files into (reference, text) parts so answers can cite page/sheet/slide."""
import csv
import io
import shutil
import zipfile
from pathlib import Path

from . import config, db

EXTENSIONS = {".pdf", ".docx", ".xlsx", ".csv", ".txt", ".md", ".pptx", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".webp"}


class DocumentError(ValueError):
    pass


def _ocr(image) -> str:
    try:
        import pytesseract
    except ImportError as e:
        raise DocumentError("OCR needs 'pip install pytesseract' and the Tesseract program (see README)") from e
    exe = shutil.which("tesseract") or r"C:\Program Files\Tesseract-OCR\tesseract.exe"
    if not Path(exe).exists():
        raise DocumentError("OCR needs the Tesseract program installed (see README)")
    pytesseract.pytesseract.tesseract_cmd = exe
    return pytesseract.image_to_string(image)


def _check_zip(path: Path):
    with zipfile.ZipFile(path) as z:
        if sum(i.file_size for i in z.infolist()) > 400_000_000:
            raise DocumentError("File expands to more than 400 MB")


def parse(path: Path) -> tuple[list[tuple[str, str]], int]:
    """Return ([(ref, text)], page_count)."""
    ext = path.suffix.lower()
    if ext not in EXTENSIONS:
        raise DocumentError(f"Unsupported file type {ext}")
    try:
        if ext in (".docx", ".xlsx", ".pptx"):
            _check_zip(path)
        if ext == ".pdf":
            from pypdf import PdfReader

            reader = PdfReader(path)
            parts = [(f"page {i}", p.extract_text() or "") for i, p in enumerate(reader.pages, 1)]
            if not any(t.strip() for _, t in parts):
                images = [(i, img) for i, p in enumerate(reader.pages, 1) for img in p.images]
                if not images:
                    raise DocumentError("No text found in this PDF")
                parts = [(f"page {i} (OCR)", _ocr(img.image)) for i, img in images[:200]]
            return parts, len(reader.pages)
        if ext == ".docx":
            from docx import Document

            d = Document(path)
            blocks = [p.text for p in d.paragraphs if p.text.strip()]
            blocks += [" | ".join(c.text for c in r.cells) for t in d.tables for r in t.rows]
            parts = [(f"section {i // 20 + 1}", "\n".join(blocks[i:i + 20])) for i in range(0, len(blocks), 20)]
            return parts, len(parts)
        if ext == ".xlsx":
            from openpyxl import load_workbook

            wb = load_workbook(path, read_only=True, data_only=True)
            parts = []
            for ws in wb.worksheets:
                rows = [" | ".join("" if c is None else str(c) for c in r) for r in ws.iter_rows(values_only=True, max_row=20000)]
                parts += [(f"sheet {ws.title}, rows {i + 1}-{min(i + 40, len(rows))}", "\n".join(rows[i:i + 40]))
                          for i in range(0, len(rows), 40)]
            n = len(wb.worksheets)
            wb.close()
            return parts, n
        if ext == ".pptx":
            from pptx import Presentation

            slides = Presentation(path).slides
            parts = [(f"slide {i}", "\n".join(s.text_frame.text for s in sl.shapes if s.has_text_frame)) for i, sl in enumerate(slides, 1)]
            return parts, len(parts)
        if ext in (".csv", ".txt", ".md"):
            text = path.read_bytes().decode("utf-8-sig", "replace")
            if ext == ".csv":
                lines = [" | ".join(r) for r in csv.reader(io.StringIO(text))]
                return [(f"rows {i + 1}-{min(i + 40, len(lines))}", "\n".join(lines[i:i + 40])) for i in range(0, len(lines), 40)], 1
            return [(f"part {i // 3000 + 1}", text[i:i + 3000]) for i in range(0, len(text), 3000)], 1
        from PIL import Image

        return [("image (OCR)", _ocr(Image.open(path)))], 1
    except DocumentError:
        raise
    except Exception as e:
        raise DocumentError(f"Could not read file (corrupt or protected): {type(e).__name__}") from e


def ingest(doc_id: str, path: Path) -> int:
    parts, pages = parse(path)
    db.run("DELETE FROM chunks WHERE doc_id=?", doc_id)
    count = 0
    for ref, text in parts:
        for i in range(0, len(text), 2000):
            chunk = text[i:i + 2200].strip()
            if chunk:
                db.insert("chunks", doc_id=doc_id, ref=ref, text=chunk)
                count += 1
    if not count:
        raise DocumentError("No readable text in this file")
    return pages


def full_text(doc_id: str) -> str:
    return "\n".join(r["text"] for r in db.q("SELECT text FROM chunks WHERE doc_id=? ORDER BY rowid", doc_id))


def retrieve(question: str, doc_ids: list[str], limit=12) -> list[dict]:
    """Full-text search (BM25) across the chosen documents."""
    from .verify import terms

    words = terms(question)
    if not words or not doc_ids:
        return []
    match = " OR ".join(f'"{w}"' for w in words)
    marks = ",".join("?" * len(doc_ids))
    return db.q(f"SELECT c.doc_id, c.ref, c.text, d.name FROM chunks c JOIN documents d ON d.id=c.doc_id "
                f"WHERE chunks MATCH ? AND c.doc_id IN ({marks}) ORDER BY bm25(chunks) LIMIT ?", match, *doc_ids, limit)


def save_upload(filename: str, data: bytes, project_id: str = "") -> dict:
    name = Path(filename.replace("\\", "/")).name[:180] or "file"
    ext = Path(name).suffix.lower()
    if ext not in EXTENSIONS:
        raise DocumentError(f"Unsupported file type: {ext or 'none'}")
    limit = db.settings()["max_file_mb"]
    if len(data) > limit * 1_000_000:
        raise DocumentError(f"File is larger than the {limit} MB limit")
    doc_id = db.new_id()
    path = config.UPLOADS / f"{doc_id}{ext}"
    path.write_bytes(data)
    record = dict(id=doc_id, project_id=project_id, name=name, path=str(path), pages=0, size=len(data),
                  status="ready", error="", created=db.now())
    try:
        record["pages"] = ingest(doc_id, path)
    except DocumentError as e:
        record.update(status="failed", error=str(e))
    db.insert("documents", **record)
    return record


def delete(doc_id: str):
    row = db.one("SELECT path FROM documents WHERE id=?", doc_id)
    if row:
        Path(row["path"]).unlink(missing_ok=True)
    db.run("DELETE FROM chunks WHERE doc_id=?", doc_id)
    db.run("DELETE FROM documents WHERE id=?", doc_id)
