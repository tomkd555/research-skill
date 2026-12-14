"""collector_item.py - what check.py, select_claims.py and screen_claims.py read of an item.

The cached page of an item's URL, whether the item is a study and carries its reading, and
the quote with its page context or its study line for a digest or a claim batch.
"""

import os

import citation_verifier as cv
from citation_text import strip_cache_header

CONTEXT = 400
# how a study produced its result, and what the quoted passage is within the study
STUDY_ENUMS = {
    "design": (
        "synthesis",
        "experiment",
        "observational",
        "benchmark",
        "simulation",
        "case",
        "theory",
        "argument",
    ),
    "role": ("result", "background", "method", "limitation", "interpretation"),
}
BASIS_MIN = 20


def page_text(run_dir, url):
    """Cached page text for a URL, or None when the page was never fetched.

    The file name derives from the URL, so a lost index.json entry (parallel collectors
    rewrite the index without a lock) does not hide a cached page.
    """
    try:
        with open(
            os.path.join(run_dir, "pages", cv.cache_name(url)), encoding="utf-8"
        ) as f:
            return strip_cache_header(f.read())
    except OSError:
        return None


def is_study(item):
    """Original research: the item names a db paper, a DOI or an arXiv id."""
    return bool(item.get("paper") or item.get("doi") or item.get("arxiv_id"))


def has_reading(item):
    return (
        all(item.get(k) in allowed for k, allowed in STUDY_ENUMS.items())
        and isinstance(item.get("basis"), str)
        and len(item["basis"].strip()) >= BASIS_MIN
    )


def context_of(text, quote):
    """The quote with up to CONTEXT characters of the cached page around it."""
    body = cv.normalize_text(text)
    nq = cv.normalize_text(quote)
    i = body.find(nq)
    if i < 0:
        return nq
    return body[max(0, i - CONTEXT) : i + len(nq) + CONTEXT]


def study_line(item):
    """The digest line that tells the writer what kind of study an item quotes, or None."""
    if not is_study(item):
        return None
    if has_reading(item):
        return f"Study: {item['design']}; {item['basis'].strip()}; quoted passage: {item['role']}"
    return "Study: design, basis and role not recorded; read the abstract before wording a sentence on it"
