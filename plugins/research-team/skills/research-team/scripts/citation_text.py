"""citation_text.py - text normalisation and quote matching for citation_verifier.py.

Pure functions with no network access: Unicode and whitespace normalisation, HTML-to-text
extraction with charset handling, and the quote containment score.
"""

import contextlib
import difflib
import html.parser
import re
import unicodedata

QUOTE_MATCH_RATIO = 0.9


def normalize_text(s):
    """Normalise to NFKC and collapse whitespace, ahead of matching a quote."""
    s = unicodedata.normalize("NFKC", s or "")
    return re.sub(r"\s+", " ", s).strip()


def strip_cache_header(text):
    """The page body of a fetch_page.py cache file: the text after its `# url:` header block."""
    return text.split("\n\n", 1)[-1] if text.startswith("# url:") else text


BLOCK_TAGS = frozenset(
    (
        "p",
        "div",
        "br",
        "li",
        "ul",
        "ol",
        "tr",
        "td",
        "th",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "section",
        "article",
        "header",
        "footer",
        "table",
        "blockquote",
        "pre",
        "title",
        "nav",
        "main",
        "aside",
        "dl",
        "dt",
        "dd",
        "figure",
        "figcaption",
        "form",
    )
)


class _TextExtractor(html.parser.HTMLParser):
    """Extract the visible text of an HTML page, dropping tags, script and style.

    Text inside inline elements joins its neighbours with no separator; a block-level tag
    puts one space, so a word or a Japanese sentence split by <strong> or <a> stays whole.
    """

    def __init__(self):
        super().__init__()
        self._skip_depth = 0
        self._parts = []

    def handle_starttag(self, tag, attrs):
        if tag in ("script", "style"):
            self._skip_depth += 1
        elif tag in BLOCK_TAGS and self._skip_depth == 0:
            self._parts.append(" ")

    def handle_endtag(self, tag):
        if tag in ("script", "style") and self._skip_depth > 0:
            self._skip_depth -= 1
        elif tag in BLOCK_TAGS and self._skip_depth == 0:
            self._parts.append(" ")

    def handle_data(self, data):
        if self._skip_depth == 0:
            self._parts.append(data)

    def get_text(self):
        return "".join(self._parts)


META_CHARSET = re.compile(
    rb"""<meta[^>]+charset\s*=\s*["']?\s*([A-Za-z0-9_\-]+)""", re.I
)


# Python's shift_jis and euc-jp are strict JIS X 0208/0212 codecs; pages written with the
# Windows and JIS X 0213 extensions need their supersets.
CHARSET_ALIASES = {
    "shift_jis": "cp932",
    "shift-jis": "cp932",
    "sjis": "cp932",
    "x-sjis": "cp932",
    "ms_kanji": "cp932",
    "windows-31j": "cp932",
    "euc-jp": "euc_jis_2004",
    "eucjp": "euc_jis_2004",
    "x-euc-jp": "euc_jis_2004",
}


def decode_body(body_bytes, encoding_hint=None):
    """Decode with the header charset, else the page's <meta> charset, else the first strict
    decode among UTF-8 and the Japanese legacy encodings (many go.jp pages send Shift_JIS
    with no header charset)."""
    meta = META_CHARSET.search(body_bytes[:4096])
    declared = [encoding_hint, meta.group(1).decode("ascii") if meta else None]
    for enc in declared:
        if not enc:
            continue
        try:
            return body_bytes.decode(
                CHARSET_ALIASES.get(enc.lower(), enc), errors="replace"
            )
        except LookupError:
            continue
    for enc in ("utf-8", "cp932", "euc_jis_2004"):
        try:
            return body_bytes.decode(enc)
        except UnicodeDecodeError:
            continue
    return body_bytes.decode("utf-8", errors="replace")


def html_to_text(body_bytes, encoding_hint=None):
    text = decode_body(body_bytes, encoding_hint)
    parser = _TextExtractor()
    # on broken HTML, match against however much text was parsed
    with contextlib.suppress(Exception):
        parser.feed(text)
    return parser.get_text()


def containment(norm_quote, norm_body):
    """How much of the quote appears, in order, somewhere in the body (0.0-1.0).

    The body is scanned with windows twice the quote's length, stepped by one quote
    length, so the quote always falls inside one window whatever its offset in the page.
    The score is the count of quote characters matched inside the window. A symmetric
    similarity ratio over an equal-length window would charge the quote for the surrounding
    page text, which made the verdict depend on where the quote happened to sit; the count
    depends only on whether the quote is there.
    """
    qlen = len(norm_quote)
    best = 0.0
    for i in range(0, max(1, len(norm_body)), qlen):
        window = norm_body[i : i + 2 * qlen]
        matcher = difflib.SequenceMatcher(None, norm_quote, window, autojunk=False)
        matched = sum(b.size for b in matcher.get_matching_blocks())
        best = max(best, matched / qlen)
        if best >= QUOTE_MATCH_RATIO:
            break
    return best
