"""collector_item.py - what check.py, select_claims.py and screen_claims.py read of an item.

The cached page of an item's URL, whether the item is a study or a figure and carries its
reading, and the quote with its page context, its study line or its figure line for a digest
or a claim batch.
"""

import json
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
# a figure item: a number that is not a study's result, read for what it measures
FIGURE_KINDS = ("figure", "estimate")
FIGURE_STATUS = ("actual", "estimate", "forecast", "target")
FIGURE_TEXT = ("value", "metric", "scope", "period", "originator")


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


def data_provider(run_dir, url):
    """The provider named in the `# data:` header line of a page data_search.py cached, or None."""
    try:
        with open(
            os.path.join(run_dir, "pages", cv.cache_name(url)), encoding="utf-8"
        ) as f:
            head = [f.readline() for _ in range(6)]
    except OSError:
        return None
    for line in head:
        if line.startswith("# data:"):
            return line.split(":", 1)[1].strip() or None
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


def is_figure(item):
    """A number outside original research: kind figure or estimate, and no study id."""
    return item.get("kind") in FIGURE_KINDS and not is_study(item)


def has_figure_reading(item):
    return item.get("status") in FIGURE_STATUS and all(
        isinstance(item.get(k), str) and item[k].strip() for k in FIGURE_TEXT
    )


def figure_line(item):
    """The digest line that tells the writer what a figure item measures, or None."""
    if not is_figure(item):
        return None
    if has_figure_reading(item):
        return (
            f"Figure: {item['value'].strip()}; {item['metric'].strip()}; scope: "
            f"{item['scope'].strip()}; period: {item['period'].strip()}; {item['status']}; "
            f"originator: {item['originator'].strip()}"
        )
    return (
        "Figure: metric, scope, period, status and originator not recorded; state the number "
        "only as the quote states it"
    )


def paper_db_record(run_dir, e):
    """The record of a paper item in its collector db, or None."""
    if not e.get("paper") or not e.get("sq"):
        return None
    try:
        with open(
            os.path.join(run_dir, "collect", f"papers_{e['sq']}.json"), encoding="utf-8"
        ) as f:
            for rec in json.load(f).get("papers", []):
                if rec.get("id") == e["paper"]:
                    return rec
    except (OSError, ValueError, AttributeError):
        pass
    return None


def paper_abstract(run_dir, e):
    """The abstract of a paper item from its collector db, or None."""
    return (paper_db_record(run_dir, e) or {}).get("abstract") or None


def evidence_context(run_dir, e):
    """A paper item's abstract, else the quote with the cached page around it, else the quote."""
    if e.get("paper"):
        return paper_abstract(run_dir, e) or e["quote"]
    text = page_text(run_dir, e["url"])
    return context_of(text, e["quote"]) if text else e["quote"]
