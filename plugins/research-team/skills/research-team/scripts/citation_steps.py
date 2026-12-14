"""citation_steps.py - the steps of one evidence check in citation_verifier.py.

Severity bookkeeping, the offline result, the read of a local page cache, the status of a
DOI or arXiv ID, the quote verdict with its cached fallback, and the retry of WARN results.
The steps that send requests take the request or match function as an argument, so the
network layer and its settings stay in citation_verifier.py.
"""

import os

from citation_text import strip_cache_header

SEVERITY_ORDER = {"PASS": 0, "WARN": 1, "CRITICAL": 2}


def bump(current, new):
    """Raise the severity, never lower it."""
    return new if SEVERITY_ORDER[new] > SEVERITY_ORDER[current] else current


def severity_after(severity, status):
    """The severity once a DOI, arXiv or quote status is known: not_found is CRITICAL, an
    error or an unfetchable body raises it to WARN."""
    if status == "not_found":
        return "CRITICAL"
    if status in ("error", "unfetchable"):
        return bump(severity, "WARN")
    return severity


def offline_fields(url, doi, arxiv_id):
    """The result fields of a source that --offline skips."""
    return {
        "url_status": "skipped",
        "archive": None,
        "doi_status": "skipped" if doi else "n/a",
        "arxiv_status": "skipped" if arxiv_id else "n/a",
        "quote_match": "skipped",
        "severity": "WARN" if (url or doi or arxiv_id) else "PASS",
        "detail": "not verified: offline mode",
    }


def local_page(cache_path):
    """Read a local source from the page cache. Returns (url_status, body, truncated, detail)."""
    if os.path.exists(cache_path):
        with open(cache_path, encoding="utf-8") as f:
            body_text = strip_cache_header(f.read())
        return (
            "local",
            body_text,
            False,
            f"read from the page cache: {cache_path}",
        )
    return (
        "unreachable",
        None,
        False,
        f"no cached file for this local source: {cache_path}",
    )


def identifier_status(value, offline, missing_detail, check):
    """The (status, detail) of a DOI or arXiv ID; `check` is called only when it is online."""
    if value and offline:
        return "skipped", "not verified: offline mode"
    if value:
        return check()
    return "n/a", missing_detail


def quote_verdict(quote, url, body_text, truncated, cache_path, check_match):
    """Match the quote against the body. Returns (quote_match, detail).

    A live page that fails to match is matched once more against fetch_page.py's cached
    extraction at `cache_path` (None for a local source or when there is no page cache);
    `check_match` is citation_verifier.check_quote_match.
    """
    if not quote:
        return "n/a", "no verbatim_quote"
    if not url:
        return (
            "unfetchable",
            "no url, so the body cannot be fetched",
        )
    quote_match, quote_detail = check_match(quote, body_text, truncated)
    if quote_match == "not_found" and cache_path:
        if os.path.exists(cache_path):
            with open(cache_path, encoding="utf-8") as f:
                cached_text = strip_cache_header(f.read())
            cached_match, cached_detail = check_match(quote, cached_text)
            if cached_match == "found":
                quote_match = "found_cached"
                quote_detail = (
                    "the live page text differs from fetch_page.py's "
                    "cached extraction; matched there instead: " + cached_detail
                )
    return quote_match, quote_detail


def needs_retry(r):
    """Is this result a WARN whose cause might be transient (worth one re-request)?"""
    return r["severity"] == "WARN" and (
        r.get("url_status") in ("unreachable", "error")
        or r.get("doi_status") == "error"
        or r.get("arxiv_status") == "error"
        or r.get("quote_match") == "unfetchable"
    )


def retry_warn_results(verify_one, log, results, timeout, throttle, pages_dir=None):
    """Re-request once every WARN result that might have been transient network trouble,
    and replace the record only when the retry does better (never worse).

    A local (file://) source is skipped: no network request changes a missing cache file.
    """
    evidence_by_id = {e.get("id"): e for e in log.get("evidence", [])}
    out = []
    for r in results:
        e = evidence_by_id.get(r["id"])
        if (
            not needs_retry(r)
            or e is None
            or (r.get("url") or "").startswith("file://")
        ):
            out.append(r)
            continue
        retry = verify_one(e, timeout, False, throttle, pages_dir=pages_dir)
        out.append(
            retry
            if SEVERITY_ORDER[retry["severity"]] < SEVERITY_ORDER[r["severity"]]
            else r
        )
    return out


def summarize_results(results, offline):
    """The run summary: the verdict and the counts over the per-evidence results."""
    critical = [r for r in results if r["severity"] == "CRITICAL"]
    warn = [r for r in results if r["severity"] == "WARN"]
    verdict = "CRITICAL" if critical else ("WARN" if warn else "PASS")

    return {
        "verdict": verdict,
        "checked_count": len(results),
        "critical_count": len(critical),
        "warn_count": len(warn),
        "offline": offline,
        "results": results,
    }
