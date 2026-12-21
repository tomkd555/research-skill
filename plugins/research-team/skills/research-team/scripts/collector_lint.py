"""collector_lint.py - the lint of one collector item for check.py.

The shape of an item (required fields, enums, dates, the study reading, the figure reading),
the cached page or paper abstract its quote must match, and the --lint run over one collector
file. No network.
"""

import json
import os
import re
import sys

import citation_verifier as cv
import paper_search as ps
from collector_item import (
    FIGURE_STATUS,
    FIGURE_TEXT,
    STUDY_ENUMS,
    has_reading,
    is_figure,
    is_study,
    page_text,
)

REQUIRED = [
    "sq",
    "claim",
    "quote",
    "url",
    "title",
    "publisher",
    "date",
    "grade",
    "cluster",
    "stance",
    "kind",
]
ENUMS = {
    "grade": ("A", "B", "C"),
    "stance": ("supports", "opposes", "context"),
    "kind": ("fact", "figure", "estimate"),
}
DATE_RE = re.compile(r"^(\d{4}(-\d{2}(-\d{2})?)?|unknown)$")
SOURCES = ("web", "academic", "data")
FILE_RE = re.compile(r"^SQ(\d+)_(" + "|".join(SOURCES) + r")\.jsonl$")

# the only differences a verbatim quote may carry: typographic quotes, dashes, soft hyphens,
# zero-width characters and whitespace
FOLD = str.maketrans(
    {
        **dict.fromkeys("\u201c\u201d\u201e\u201f\u2033", '"'),
        **dict.fromkeys("\u2018\u2019\u201a\u201b\u2032", "'"),
        **dict.fromkeys("\u2010\u2011\u2012\u2013\u2014\u2015\u2212", "-"),
        **dict.fromkeys("\u00ad\u200b\u200c\u200d\ufeff", None),
    }
)


def read_jsonl(path):
    """Return [(line_number, item or None, error or None)] for the non-blank lines."""
    rows = []
    with open(path, encoding="utf-8") as f:
        for k, line in enumerate(f, 1):
            if not line.strip():
                continue
            try:
                item = json.loads(line)
            except json.JSONDecodeError as exc:
                rows.append((k, None, f"invalid JSON ({exc.msg})"))
                continue
            if not isinstance(item, dict):
                rows.append(
                    (k, None, "the line holds a value other than a JSON object")
                )
                continue
            rows.append((k, item, None))
    return rows


def paper_record(run_dir, item, dbs):
    """Return (db record, None) for a paper item, or (None, reason)."""
    sq = str(item.get("sq", ""))
    name = f"collect/papers_{sq}.json"
    if sq not in dbs:
        try:
            dbs[sq] = {
                p["id"]: p
                for p in ps._load_db(os.path.join(run_dir, name)).get("papers", [])
            }
        except SystemExit:  # _load_db exits on a missing or unreadable db
            path = os.path.join(run_dir, name)
            dbs[sq] = f"malformed papers db {name}" if os.path.exists(path) else {}
        except (ValueError, AttributeError, TypeError, KeyError) as exc:
            dbs[sq] = f"malformed papers db {name}: {exc}"
    if isinstance(dbs[sq], str):
        return None, dbs[sq]
    rec = dbs[sq].get(item["paper"])
    if rec is None:
        return None, f"paper {item['paper']} is not in {name}"
    return rec, None


def same_id(a, b):
    return not a or not b or str(a).strip().lower() == str(b).strip().lower()


def squeeze(text):
    """The text a verbatim quote is compared on: NFKC, FOLD applied, whitespace removed."""
    return re.sub(r"\s+", "", cv.normalize_text(text).translate(FOLD))


def numbers_present(quote, body):
    """Every digit run of the quote must stand alone somewhere in the body (both normalised)."""
    nq, nb = cv.normalize_text(quote), cv.normalize_text(body)
    return all(
        re.search(r"(?<!\d)" + re.escape(n) + r"(?!\d)", nb)
        for n in re.findall(r"\d+", nq)
    )


def file_sq_error(path, item):
    """Reason when the item's sq differs from the SQ in its collector file name, else None."""
    m = FILE_RE.match(os.path.basename(path))
    if m and item.get("sq") != f"SQ{m.group(1)}":
        return f"sq {item.get('sq')!r} differs from the file name's SQ{m.group(1)}"
    return None


def study_error(item):
    """Reason when a study item lacks its reading (design, basis, role), else None."""
    if not is_study(item):
        return None
    for key, allowed in STUDY_ENUMS.items():
        if item.get(key) not in allowed:
            return f"a study item (paper, doi or arxiv_id set) needs {key}: one of {', '.join(allowed)}"
    if not has_reading(item):
        return (
            "a study item needs basis: who or what was studied and how many, where and when, "
            "what was measured and against what"
        )
    return None


def figure_error(item):
    """Reason when a figure item lacks its reading or its value is not in the quote, else None.

    A figure item is one of kind figure or estimate that is not a study. Its value is the
    number as the source prints it, so it must sit inside the quote.
    """
    value = item.get("value")
    if value not in (None, "") and (
        not isinstance(value, str)
        or squeeze(value) not in squeeze(item.get("quote", ""))
    ):
        return (
            "value must be one number with its unit, copied from inside the quote as the "
            "source prints it (one figure per item; a passage with no number is kind fact)"
        )
    if not is_figure(item):
        return None
    for key in FIGURE_TEXT:
        if not isinstance(item.get(key), str) or not item[key].strip():
            return (
                f"a figure item (kind figure or estimate) needs {key}: value, metric, scope, "
                "period and originator are required"
            )
    if item.get("status") not in FIGURE_STATUS:
        return f"a figure item needs status: one of {', '.join(FIGURE_STATUS)}"
    if item["kind"] == "figure" and item["status"] in ("forecast", "target"):
        return "a forecast or a target is kind estimate, not figure"
    return None


def bare_ids(item):
    """Strip the URL and scheme prefixes from doi and arxiv_id: the paper db and the resolvers
    take the bare id."""
    if isinstance(item.get("doi"), str):
        item["doi"] = re.sub(
            r"^(https?://(dx\.)?doi\.org/|doi:)\s*", "", item["doi"].strip(), flags=re.I
        )
    if isinstance(item.get("arxiv_id"), str):
        item["arxiv_id"] = re.sub(
            r"^(https?://arxiv\.org/abs/|arxiv:)\s*",
            "",
            item["arxiv_id"].strip(),
            flags=re.I,
        )


def lint_item(run_dir, item, dbs):
    """Return (reason or None, quote_match). The shape, the page and the quote, no network.

    The item's doi and arxiv_id are brought to their bare form first.
    """
    bare_ids(item)
    for key in REQUIRED:
        if item.get(key) in (None, ""):
            return f"missing required field {key}", None
    for key in ("sq", "claim", "quote", "url", "title", "publisher", "cluster"):
        if not isinstance(item[key], str):
            return f"field {key} must be a string", None
    for key, allowed in ENUMS.items():
        if item[key] not in allowed:
            return f"unknown {key} value {item[key]!r}", None
    if not isinstance(item["date"], str) or not DATE_RE.match(item["date"]):
        return f"bad date {item['date']!r}", None
    if item.get("paper"):
        rec, err = paper_record(run_dir, item, dbs)
        if err:
            return err, None
        if not (
            same_id(item.get("doi"), rec.get("doi"))
            and same_id(item.get("arxiv_id"), rec.get("arxiv_id"))
        ):
            return "paper id points to a different record", None
        abstract = rec.get("abstract") or ""
        if ps.norm_text(item["quote"]) not in ps.norm_text(abstract):
            return f"quote not found in the abstract of {item['paper']}", "not_found"
        if not numbers_present(item["quote"], abstract):
            return "a number in the quote is absent from the page", "not_found"
        return None, "found"
    text = page_text(run_dir, item["url"])
    if text is None:
        return f"no cached page for {item['url']} in pages/", None
    if squeeze(item["quote"]) not in squeeze(text):
        if not numbers_present(item["quote"], text):
            return "a number in the quote is absent from the page", "not_found"
        match, detail = cv.check_quote_match(item["quote"], text)
        if match != "found":
            return f"quote not found in the cached page ({detail})", match
        return (
            f"quote not verbatim in the cached page ({detail}); copy it again from the page",
            "not_found",
        )
    return None, "found"


def run_lint(run_dir, path):
    dbs = {}
    failures = count = 0
    name = os.path.basename(path)
    bad_name = not FILE_RE.match(name)
    if bad_name:  # the merge skips such a file, so its items would be lost
        print(
            f"file {name}: the name is outside SQn_web.jsonl / SQn_academic.jsonl / "
            "SQn_data.jsonl"
        )
    for k, item, err in read_jsonl(path):
        count += 1
        if err is None:
            err, _ = lint_item(run_dir, item, dbs)
        if err is None:
            err = file_sq_error(path, item) or study_error(item) or figure_error(item)
        if err:
            failures += 1
            print(f"line {k}: {err}")
    print(f"{count} items, {failures} failing", file=sys.stderr)
    return 1 if failures or bad_name else 0
