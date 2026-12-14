"""page_extract.py - take the text out of a fetched body or a local file for fetch_page.py.

PDF (through pypdf when installed), DOCX, HTML and plain text, chosen by the content of a
fetched body or by the extension of a local file.
"""

import io
import os
import xml.etree.ElementTree as ET
import zipfile
import zlib

from citation_text import decode_body, html_to_text

PLAIN_TYPES = {"text/plain", "text/csv", "application/json"}

TEXT_EXTS = {".txt", ".md", ".csv", ".json", ".log"}
MARKUP_EXTS = {".html", ".htm", ".xml"}
DOCX_NS = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def pdf_text(source):
    """Extract text from a PDF's text layer. `source` is a path or a file-like object.

    Returns (text, missing_detail); missing_detail is set only when pypdf itself cannot be
    imported. A PDF that imports but fails to parse (corrupt, image-only) comes back as an
    empty string, which the caller's min_chars check then reports as "thin".
    # ponytail: pypdf text layer only; PyMuPDF if column/table layout matters
    """
    try:
        import pypdf
    except ImportError:
        return "", "PDF text extraction needs pypdf (pip install pypdf)"
    try:
        reader = pypdf.PdfReader(source)
        text = "".join(page.extract_text() or "" for page in reader.pages)
    except Exception:
        text = ""
    return text, None


def docx_text(path):
    """Extract text from a .docx via word/document.xml (stdlib zipfile + ElementTree).

    Every w:t text node is joined within its w:p paragraph, and paragraphs are joined with
    line breaks, so a Grep for a sentence still finds it on one cache line after wrap_text.
    """
    with zipfile.ZipFile(path) as zf:
        xml_bytes = zf.read("word/document.xml")
    root = ET.fromstring(xml_bytes)
    paragraphs = []
    for p in root.iter(DOCX_NS + "p"):
        paragraphs.append("".join(t.text or "" for t in p.iter(DOCX_NS + "t")))
    return "\n".join(paragraphs)


def extract_local_text(path):
    """Extract text from a local file by extension.

    Returns (text, status, detail); status is None on a supported extension (even one
    that extracts to nothing) and "unsupported" otherwise.
    """
    ext = os.path.splitext(path)[1].lower()
    if ext in TEXT_EXTS:
        with open(path, "rb") as f:
            return decode_body(f.read()), None, None
    if ext in MARKUP_EXTS:
        with open(path, "rb") as f:
            raw = f.read()
        return html_to_text(raw, None), None, None
    if ext == ".docx":
        return docx_text(path), None, None
    if ext == ".pdf":
        text, missing = pdf_text(path)
        if missing:
            return "", "unsupported", missing
        return text, None, None
    return "", "unsupported", f"unsupported file type: {ext or '(no extension)'}"


def decompress(raw, encoding):
    """Undo a gzip or deflate Content-Encoding; other bodies come back as they are."""
    enc = (encoding or "").strip().lower()
    if enc in ("gzip", "x-gzip"):
        return zlib.decompress(raw, 47)
    if enc == "deflate":
        try:
            return zlib.decompress(raw)
        except zlib.error:
            return zlib.decompress(
                raw, -15
            )  # some servers send raw deflate with no zlib header
    return raw


def body_text(raw, headers):
    """Extract (text, None) from a fetched body by its content, else (None, unsupported detail)."""
    # get_content_type() reports text/plain when the header is absent; treat that as unknown
    ctype = (
        headers.get_content_type()
        if headers is not None and headers.get("Content-Type")
        else ""
    )
    charset = headers.get_content_charset() if headers is not None else None
    if raw[:5] == b"%PDF-":
        text, missing = pdf_text(io.BytesIO(raw))
        return (None, missing) if missing else (text, None)
    if raw[:2] == b"PK":
        try:
            with zipfile.ZipFile(io.BytesIO(raw)) as zf:
                names = zf.namelist()
        except zipfile.BadZipFile:
            names = (
                None  # text that starts with "PK", such as "PKCS #11", falls through
            )
        if names is not None:
            if "word/document.xml" not in names:
                return None, f"unsupported content type: {ctype or 'zip'}"
            try:
                return docx_text(io.BytesIO(raw)), None
            except (
                Exception
            ) as exc:  # a corrupt entry or malformed XML, as ingest_one reports
                return None, f"unreadable DOCX: {exc.__class__.__name__}: {exc}"
    if ctype in PLAIN_TYPES:
        return decode_body(raw, charset), None
    if ctype.startswith("text/") or ctype in (
        "",
        "application/xhtml+xml",
        "application/xml",
    ):
        return html_to_text(raw, charset), None
    return None, f"unsupported content type: {ctype}"
