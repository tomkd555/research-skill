"""source_map.py - the sections of sources.md that map where the run looked and what it missed.

Used by report_check.py: the calc ledger, the data APIs data_search.py queried or had to skip,
the pages fetch_page.py could not cache (paywalled, JavaScript-rendered, unreachable), and the
frames' own lists of what desk research does not reach. Each section is built from a log
file or a frame file, so what the run did not find is stated by the script.
"""

import json
import os
import re

import citation_verifier as cv

FRAMES_DIR = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "references", "frames"
)
FRAMES_RE = re.compile(r"Frames:\s*([A-Za-z][A-Za-z, ]*)")
BEYOND_HEADING = "## Beyond desk research"


def cell(v):
    return str(v).replace("|", "/").replace("\n", " ").strip()


def log_rows(path):
    """The JSON objects of a log file; a broken line is skipped."""
    try:
        with open(path, encoding="utf-8") as f:
            lines = f.readlines()
    except OSError:  # a run that logged nothing has no such file
        return []
    rows = []
    for line in lines:
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict):
            rows.append(obj)
    return rows


def calc_section(calcs, cited_calcs):
    out = ["## Calculations", ""]
    out += [
        f"- {c['text']}"
        + (f" - {c['label']}" if c.get("label") else "")
        + ("" if c["id"] in cited_calcs else " (not cited)")
        for c in calcs.values()
    ] or ["- none"]
    return out + [""]


def data_section(run_dir):
    rows = log_rows(os.path.join(run_dir, "pages", "data_log.jsonl"))
    out = ["## Data sources", ""]
    if not rows:
        return out + ["- no structured-data query was run", ""]
    out += ["| provider | query | result | url |", "|---|---|---|---|"]
    seen = set()
    for r in rows:
        key = (r.get("provider"), r.get("query"), r.get("status"))
        if key in seen:
            continue
        seen.add(key)
        out.append(
            "| "
            + " | ".join(
                cell(r.get(k, "")) for k in ("provider", "query", "status", "url")
            )
            + " |"
        )
    return out + [""]


def unreached_section(run_dir):
    """Pages a fetch failed on and no later fetch cached."""
    rows = log_rows(os.path.join(run_dir, "pages", "fetch_log.jsonl"))
    out = [
        "## Sources not reached",
        "",
        "Pages a collector tried and could not read (paywalled, rendered by script, a scanned "
        "PDF, unreachable). Nothing in the report rests on them.",
        "",
    ]
    last = {}
    for r in rows:
        if isinstance(r.get("url"), str):
            last[r["url"]] = r
    missed = [
        r
        for url, r in last.items()
        if not os.path.exists(os.path.join(run_dir, "pages", cv.cache_name(url)))
    ]
    if not missed:
        return out + ["- none", ""]
    out += ["| url | status | detail |", "|---|---|---|"]
    out += [
        "| "
        + " | ".join(cell(r.get(k, "")) for k in ("url", "status", "detail"))
        + " |"
        for r in missed
    ]
    return out + [""]


def frame_names(run_dir):
    try:
        with open(os.path.join(run_dir, "brief.md"), encoding="utf-8") as f:
            m = FRAMES_RE.search(f.read())
    except OSError:
        return []
    names = [n.strip().lower() for n in m.group(1).split(",")] if m else []
    return [n for n in names if n and n != "none"]


def beyond_section(run_dir):
    """The frames' lists of what desk research does not reach, for the frames the brief names."""
    out = []
    for name in frame_names(run_dir):
        try:
            with open(os.path.join(FRAMES_DIR, name + ".md"), encoding="utf-8") as f:
                text = f.read()
        except OSError:
            continue
        if BEYOND_HEADING not in text:
            continue
        body = text.split(BEYOND_HEADING, 1)[1].split("\n## ", 1)[0].strip()
        out += [f"### {name}", "", body, ""]
    if not out:
        return []
    return [
        "## Beyond desk research",
        "",
        "What public sources rarely settle for this kind of subject, whatever the run found. "
        "Interviews, paid reports or internal data answer these.",
        "",
    ] + out
