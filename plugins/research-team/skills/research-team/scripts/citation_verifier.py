#!/usr/bin/env python3
"""citation_verifier.py - machine verification of the citations in evidence_log.json.

check.py imports check_quote_match, normalize_text and cache_name, and calls run() once per
merge for URL reachability and DOI/arXiv resolution (empty quote); the command
line below reads a ledger in the {"evidence": [...]} shape. It
checks the HTTP reachability of every source URL, resolves DOIs and arXiv IDs, and matches
each verbatim_quote against the body of its source. Standard library only (it uses the
network).

The checks run in parallel under a per-host throttle (--workers, 8 by default). The interval
between requests to one host stays at REQUEST_INTERVAL, the same as the serial version, so
the load any one server sees is unchanged. The output follows the input order (evidence ID
order) and is deterministic.

Examples:
    python citation_verifier.py evidence_log.json
    python citation_verifier.py evidence_log.json --only E1,E3 --json
    python citation_verifier.py evidence_log.json --workers 1
    python citation_verifier.py evidence_log.json --offline
    python citation_verifier.py --sample > evidence_log.json

Output: citation_check.json, written by default to the directory of the input file. Every
evidence ID carries a severity (PASS/WARN/CRITICAL). A not_found result (the quote does not
match, or the DOI/arXiv ID does not resolve) is a CRITICAL candidate; check.py marks the item
failed. This script never rewrites evidence_log.json itself - writing verdicts
back is the parent's and the verifier's job.

Exit codes: 0 = PASS or WARN only / 1 = at least one CRITICAL / 2 = usage or I/O error
"""

import concurrent.futures
import contextlib
import hashlib
import json
import os
import random
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

import citation_resolvers
from citation_body import read_capped
from citation_cli import build_parser, print_summary
from citation_sample import SAMPLE
from citation_steps import (
    bump,
    identifier_status,
    local_page,
    offline_fields,
    quote_verdict,
    retry_warn_results,
    severity_after,
    summarize_results,
)
from citation_text import (
    QUOTE_MATCH_RATIO,
    containment,
    html_to_text,
    normalize_text,
)

USER_AGENT = "research-team-citation-verifier/1.0 (stdlib urllib; research-team skill)"
DEFAULT_TIMEOUT = 15.0
MAX_BODY_BYTES = (
    2_000_000  # cap the body fetched, still far more than a quote match needs
)
PDF_MAX_BYTES = 50_000_000  # a PDF is read whole, because pypdf cannot parse a cut file
REQUEST_INTERVAL = (
    0.5,
    1.0,
)  # minimum interval in seconds, per host, out of respect for robots
HOST_MIN_INTERVAL = {
    "export.arxiv.org": 3.0
}  # the spacing the arXiv API terms of use state
DEFAULT_WORKERS = 8  # default parallelism; HostThrottle keeps the per-host interval
MAX_WORKERS = 16  # beyond this the interval on shared API hosts sets the ceiling anyway


def _configure_stdout():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass


def cache_name(url):
    """The page-cache file name for a URL (also used by fetch_page.py, which imports this)."""
    return hashlib.sha1(url.encode("utf-8")).hexdigest()[:16] + ".txt"


class HostThrottle:
    """Throttle that keeps a minimum interval between requests to the same host.

    Each host holds a reservation for the earliest time the next request to it may start.
    A caller takes the reservation, releases the lock, and only then sleeps until that time,
    so every server sees requests at least REQUEST_INTERVAL apart while requests to
    different hosts never wait on each other.

    The host lock is deliberately not held while sleeping. Holding it would let a task
    bound for a slow shared host (api.crossref.org, export.arxiv.org, archive.org) occupy a
    worker for the whole response time of the task ahead of it, and work on other hosts
    would never start. The reservation scheme allows requests to one host to overlap when
    responses are slower than the interval, and in exchange the waiting never chains onto
    response times.
    """

    def __init__(self, interval=None):
        # Read the default from the module constant at call time, so a test can swap
        # REQUEST_INTERVAL out.
        self._interval = interval or REQUEST_INTERVAL
        self._guard = threading.Lock()
        self._next_free = {}  # host -> time.monotonic() when the next request may start
        self._rand = random.Random(
            0
        )  # only draws wait times; no effect on the verdicts

    @contextlib.contextmanager
    def slot(self, url):
        host = (urllib.parse.urlsplit(url).hostname or "").lower()
        with self._guard:
            now = time.monotonic()
            start = max(now, self._next_free.get(host, now))
            # an interval of (0, 0) switches throttling off, so it drops the host floor too
            floor = HOST_MIN_INTERVAL.get(host, 0.0) if self._interval[1] > 0 else 0.0
            gap = max(self._rand.uniform(*self._interval), floor)
            self._next_free[host] = start + gap
        wait = start - time.monotonic()
        if wait > 0:
            time.sleep(wait)
        yield


def http_fetch(
    url, timeout, method="GET", throttle=None, max_bytes=None, pdf_max_bytes=None
):
    """Send a GET or HEAD. Returns (status, body, headers, error, truncated); never raises.

    The size cap is chosen per call: `max_bytes` (MAX_BODY_BYTES by default) for a page,
    `pdf_max_bytes` (PDF_MAX_BYTES by default) when the body is a PDF. `truncated` is True
    when the cap cut the body.
    """
    max_bytes = MAX_BODY_BYTES if max_bytes is None else max_bytes
    pdf_max_bytes = PDF_MAX_BYTES if pdf_max_bytes is None else pdf_max_bytes
    req = urllib.request.Request(url, method=method, headers={"User-Agent": USER_AGENT})
    ctx = throttle.slot(url) if throttle is not None else contextlib.nullcontext()
    try:
        with ctx, urllib.request.urlopen(req, timeout=timeout) as resp:
            status = resp.getcode()
            body, truncated = (
                read_capped(resp, timeout, max_bytes, pdf_max_bytes)
                if method == "GET"
                else (b"", False)
            )
            return status, body, resp.headers, None, truncated
    except urllib.error.HTTPError as e:
        return e.code, None, None, str(e), False
    except Exception as e:
        # Record network failures (timeout, URLError, ConnectionError) and carry on
        return None, None, None, str(e), False


def http_request(url, timeout, method="GET", throttle=None):
    """Send a GET or HEAD. Returns (status, body, encoding, error) and never raises."""
    # a PDF keeps the page cap here: callers match text and never parse the PDF
    status, body, headers, err, _ = http_fetch(
        url, timeout, method, throttle, pdf_max_bytes=MAX_BODY_BYTES
    )
    return (
        status,
        body,
        headers.get_content_charset() if headers is not None else None,
        err,
    )


def check_url_reachability(url, timeout, need_body, throttle=None):
    """Check that a URL is reachable. Returns (url_status, body_text_or_None, truncated, detail).

    Where the body is needed - that is, wherever the evidence unit carries a quote, which is
    nearly always, since the quote is a required field - only a GET is sent, no HEAD. The
    GET's status settles reachability just as well. Sending a HEAD first would double the
    number of requests, and on an unreachable URL it would double the timeout wait too.
    """
    if need_body:
        g_status, body, ctype, g_err = http_request(
            url, timeout, method="GET", throttle=throttle
        )
        if g_status is not None and g_status < 400:
            text = html_to_text(body, ctype) if body is not None else None
            truncated = body is not None and len(body) >= MAX_BODY_BYTES
            return "reachable", text, truncated, f"GET {g_status}"
        return "unreachable", None, False, f"GET failed: {g_err or g_status}"

    h_status, _, _, h_err = http_request(url, timeout, method="HEAD", throttle=throttle)
    if h_status is not None and h_status < 400:
        return "reachable", None, False, f"HEAD {h_status}"

    # The HEAD errored or is unsupported, so fall back to a GET
    g_status, _, _, g_err = http_request(url, timeout, method="GET", throttle=throttle)
    if g_status is not None and g_status < 400:
        return "reachable", None, False, f"GET {g_status} (HEAD failed: {h_err})"
    return (
        "unreachable",
        None,
        False,
        f"GET failed: {g_err or g_status} (HEAD failed: {h_err})",
    )


def check_quote_match(quote, body_text, truncated=False):
    """Match a verbatim_quote against the source body.

    Returns (quote_match, detail); quote_match is found, not_found or unfetchable.
    """
    if body_text is None:
        return (
            "unfetchable",
            "the body could not be fetched (possibly a 403 or a JS-only page)",
        )
    norm_quote = normalize_text(quote)
    norm_body = normalize_text(body_text)
    if not norm_quote:
        return "not_found", "the verbatim_quote is empty"
    if norm_quote in norm_body:
        return "found", "the quote appears in the body"
    if not norm_body:
        return "not_found", "the body is empty"
    best = containment(norm_quote, norm_body)
    if best >= QUOTE_MATCH_RATIO:
        return "found", (
            f"found a window matching {best:.2f} of the quote "
            f"(difflib, threshold {QUOTE_MATCH_RATIO})"
        )
    if truncated:
        # The body was cut at the fetch limit. A quote beyond the cut may well be genuine.
        return "unfetchable", (
            f"the best match is {best:.2f}, but the body was cut at "
            f"{MAX_BODY_BYTES} bytes (the quote may lie past the cut)"
        )
    return "not_found", (
        f"the best match is {best:.2f}, below the threshold {QUOTE_MATCH_RATIO}"
    )


def verify_one(e, timeout, offline, throttle=None, pages_dir=None):
    eid = e.get("id", "?")
    src = e.get("source") or {}
    quote = e.get("verbatim_quote", "")
    url = src.get("url", "")
    doi = src.get("doi")
    arxiv_id = src.get("arxiv_id")
    result = {"id": eid, "url": url, "doi": doi, "arxiv_id": arxiv_id}

    # A local source (fetch_page.py's ingest_one, url starting with file://, or a source
    # that carries local_path) needs no network for its own check, so it runs even under
    # --offline; only its doi/arxiv fields, if any, still honour that flag below.
    is_local = url.startswith("file://") or bool(src.get("local_path"))

    if offline and not is_local:
        result.update(offline_fields(url, doi, arxiv_id))
        return result

    notes = []
    severity = "PASS"
    cache_path = os.path.join(pages_dir or "", cache_name(url))

    if is_local:
        url_status, body_text, truncated, detail = local_page(cache_path)
    elif url:
        need_body = bool(quote)
        url_status, body_text, truncated, detail = check_url_reachability(
            url, timeout, need_body, throttle
        )
    else:
        url_status, body_text, truncated, detail = "skipped", None, False, "no url"
    notes.append(f"url: {detail}")
    if url_status == "unreachable":
        severity = bump(severity, "WARN")

    archive = None
    if url_status == "unreachable" and not is_local:
        archive, wb_detail = citation_resolvers.check_wayback(
            http_request, url, timeout, throttle
        )
        notes.append(f"wayback: {wb_detail}")

    # Reaching this line with offline True means is_local was True (the early return above
    # covers every other case), so this guard also keeps a local source's own doi/arxiv
    # fields from reaching the network under --offline.
    doi_status, doi_detail = identifier_status(
        doi,
        offline,
        "no source.doi",
        lambda: citation_resolvers.check_doi(http_request, doi, timeout, throttle),
    )
    notes.append(f"doi: {doi_detail}")
    severity = severity_after(severity, doi_status)

    arxiv_status, arxiv_detail = identifier_status(
        arxiv_id,
        offline,
        "no source.arxiv_id",
        lambda: citation_resolvers.check_arxiv(
            http_request, arxiv_id, timeout, throttle
        ),
    )
    notes.append(f"arxiv: {arxiv_detail}")
    severity = severity_after(severity, arxiv_status)

    quote_match, quote_detail = quote_verdict(
        quote,
        url,
        body_text,
        truncated,
        cache_path if pages_dir and not is_local else None,
        check_quote_match,
    )
    notes.append(f"quote: {quote_detail}")
    severity = severity_after(severity, quote_match)

    result.update(
        {
            "url_status": url_status,
            "archive": archive,
            "doi_status": doi_status,
            "arxiv_status": arxiv_status,
            "quote_match": quote_match,
            "severity": severity,
            "detail": " / ".join(notes),
        }
    )
    return result


def run(
    log,
    only_ids,
    timeout,
    offline,
    workers=DEFAULT_WORKERS,
    pages_dir=None,
    retry_warn=False,
):
    evidence = log.get("evidence", [])
    if only_ids:
        wanted = set(only_ids)
        evidence = [e for e in evidence if e.get("id") in wanted]

    throttle = None
    if offline or workers <= 1 or len(evidence) <= 1:
        results = [
            verify_one(e, timeout, offline, pages_dir=pages_dir) for e in evidence
        ]
    else:
        throttle = HostThrottle()
        n = min(workers, MAX_WORKERS, len(evidence))
        with concurrent.futures.ThreadPoolExecutor(max_workers=n) as ex:
            # map returns results in input order, so results stays in evidence ID order
            results = list(
                ex.map(
                    lambda e: verify_one(
                        e, timeout, offline, throttle, pages_dir=pages_dir
                    ),
                    evidence,
                )
            )

    if retry_warn and not offline:
        results = retry_warn_results(
            verify_one, log, results, timeout, throttle or HostThrottle(), pages_dir
        )

    return summarize_results(results, offline)


def main():
    _configure_stdout()
    parser = build_parser(DEFAULT_TIMEOUT, DEFAULT_WORKERS, REQUEST_INTERVAL)
    args = parser.parse_args()

    if args.sample:
        print(json.dumps(SAMPLE, ensure_ascii=False, indent=2))
        return 0

    if not args.log:
        parser.error("give the path to evidence_log.json, or --sample")

    try:
        with open(args.log, encoding="utf-8") as f:
            log = json.load(f)
    except OSError as e:
        print(f"error: cannot read the file: {e}", file=sys.stderr)
        return 2
    except json.JSONDecodeError as e:
        print(f"error: the file is not valid JSON: {e}", file=sys.stderr)
        return 2

    only_ids = (
        [x.strip() for x in args.only.split(",") if x.strip()] if args.only else None
    )
    log_dir = os.path.dirname(os.path.abspath(args.log)) or "."
    pages_dir = args.pages_dir or os.path.join(log_dir, "pages")

    summary = run(
        log,
        only_ids,
        args.timeout,
        args.offline,
        args.workers,
        pages_dir=pages_dir,
        retry_warn=args.retry_warn,
    )

    output_path = args.output or os.path.join(log_dir, "citation_check.json")
    try:
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(summary, f, ensure_ascii=False, indent=2)
    except OSError as e:
        print(f"error: cannot write the output file: {e}", file=sys.stderr)
        return 2

    print_summary(summary, output_path, args.json)

    return 1 if summary["critical_count"] else 0


if __name__ == "__main__":
    sys.exit(main())
