"""page_text.py - how a cached page's text is wrapped, and when it is not text at all.

fetch_page.py and data_pages.py wrap what they cache at about 200 characters, so one grep
hit is one line of reading. A PDF whose fonts carry no Unicode mapping extracts to control
and unassigned characters; fetch_page.py reports such a page unreadable instead of caching it.
"""

import unicodedata

WRAP_WIDTH = 200  # target line length; one grep hit is one line of reading
# above this share of unmapped characters, the text layer is not text
GARBLED_SHARE = 0.1
BREAK_CHARS = (" ", ".", ",", ";", "。", "、", "）", "」")
NUMBER_CHARS = frozenset("0123456789.,%")


def garbled_share(text):
    """Share of the non-space characters that are control, private-use or unassigned.

    A PDF whose fonts carry no Unicode mapping extracts to such characters: the text is long
    enough to pass the length check and holds nothing a quote could be matched against.
    """
    body = [c for c in text if not c.isspace()]
    if not body:
        return 0.0
    bad = sum(
        1
        for c in body
        if c == "\ufffd" or unicodedata.category(c) in ("Cc", "Co", "Cn")
    )
    return bad / len(body)


def garbled_result(url, text):
    """The result for a text layer that is mostly unmapped characters, else None."""
    share = garbled_share(text)
    if share <= GARBLED_SHARE:
        return None
    return {
        "url": url,
        "status": "unreadable",
        "path": None,
        "chars": len(text),
        "detail": f"{share:.0%} of the extracted characters are unmapped (a font "
        "without a text encoding); find an HTML copy or another source",
    }


def _inside_number(s, p):
    """True when a cut before s[p] would fall between two characters of a number."""
    return 0 < p < len(s) and s[p - 1] in NUMBER_CHARS and s[p] in NUMBER_CHARS


def wrap_text(s, width=WRAP_WIDTH):
    """Wrap the body at about `width`, breaking after a break character where there is one.

    A cut never falls inside a number such as 1,200.5 or 26.5%, so a grep for the figure
    finds it on one line.
    """
    lines = []
    i, n = 0, len(s)
    while i < n:
        if n - i <= width:
            lines.append(s[i:])
            break
        cut = next(
            (
                j + 1
                for j in range(width - 1, width // 2 - 1, -1)
                if s[i + j] in BREAK_CHARS and not _inside_number(s, i + j + 1)
            ),
            None,
        )
        if cut is None:
            cut = width
            while _inside_number(s, i + cut):
                cut += 1  # move the cut to the end of the number run
        lines.append(s[i : i + cut])
        i += cut
    return "\n".join(lines)
