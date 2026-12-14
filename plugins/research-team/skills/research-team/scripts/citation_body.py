"""citation_body.py - the capped read of an HTTP response body for citation_verifier.py."""

import time

WHOLE_TYPES = {
    "application/pdf",
    "application/zip",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
}


def read_capped(resp, timeout, max_bytes, pdf_max_bytes):
    """Read the body in chunks up to the cap (the document cap for a PDF or a zip such as DOCX).

    Returns (body, truncated). A PDF or zip is known by its Content-Type or its first bytes;
    neither parses when cut. The read stops with TimeoutError once the whole request has run
    past twice `timeout` (eight times under the larger document cap), because the socket
    timeout alone restarts on every chunk.
    """
    start = time.monotonic()
    whole = resp.headers.get_content_type() in WHOLE_TYPES
    chunks, size, cap, factor = [], 0, None, 2
    while True:
        chunk = resp.read1(65536)
        if not chunk:
            return b"".join(chunks), False
        chunks.append(chunk)
        size += len(chunk)
        if cap is None and size >= 5:
            head = b"".join(chunks)[:5]
            whole = whole or head == b"%PDF-" or head[:2] == b"PK"
            cap = pdf_max_bytes if whole else max_bytes
            factor = 8 if cap > max_bytes else 2
        if cap is not None and size >= cap:
            body = b"".join(chunks)
            return body[:cap], len(body) > cap or bool(resp.read1(1))
        if time.monotonic() > start + factor * timeout:
            raise TimeoutError(
                f"timed out: the response took more than {factor} times the timeout"
            )
