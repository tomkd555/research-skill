"""citation_resolvers.py - Wayback, DOI and arXiv lookups for citation_verifier.py.

Each lookup takes `request`, a callable shaped like citation_verifier.http_request
(url, timeout, method, throttle) -> (status, body, encoding, error), and sends its requests
through it.
"""

import json
import re
import urllib.parse


def check_wayback(request, url, timeout, throttle=None):
    """Query the Wayback Availability API. Returns (archive_dict_or_None, detail)."""
    api = "https://archive.org/wayback/available?url=" + urllib.parse.quote(
        url, safe=""
    )
    status, body, _, err = request(api, timeout, method="GET", throttle=throttle)
    if status != 200 or body is None:
        return None, f"the Wayback query failed: {err or status}"
    try:
        data = json.loads(body.decode("utf-8", errors="replace"))
    except json.JSONDecodeError:
        return None, "the Wayback response is not valid JSON"
    closest = (data.get("archived_snapshots") or {}).get("closest")
    if not closest or not closest.get("available"):
        return None, "the Wayback Machine holds no snapshot"
    return {
        "wayback_url": closest.get("url", ""),
        "timestamp": closest.get("timestamp", ""),
    }, "the Wayback Machine holds a snapshot"


def check_doi(request, doi, timeout, throttle=None):
    """Resolve a DOI. Returns (status, detail); status is resolved, not_found or error.

    Crossref is asked first, and on a 404 the query falls back to doi.org's registration
    agency (RA) API. Without that fallback a real DOI registered outside Crossref - a
    DataCite one, say, such as an arXiv DOI under 10.48550/... - would be called a
    fabrication on the strength of a Crossref 404 alone. Only a DOI the RA API does not
    know either comes back as not_found.
    """
    api = "https://api.crossref.org/works/" + urllib.parse.quote(doi, safe="")
    status, _body, _, err = request(api, timeout, method="GET", throttle=throttle)
    if status == 200:
        return "resolved", "resolved through Crossref"
    if status != 404:
        return "error", f"the Crossref query errored: {err or status}"

    ra_api = "https://doi.org/ra/" + urllib.parse.quote(doi, safe="/")
    ra_status, ra_body, _, ra_err = request(
        ra_api, timeout, method="GET", throttle=throttle
    )
    if ra_status != 200 or ra_body is None:
        return (
            "error",
            f"Crossref returned 404 and the doi.org RA query errored: {ra_err or ra_status}",
        )
    try:
        entries = json.loads(ra_body.decode("utf-8", errors="replace"))
        entry = entries[0] if isinstance(entries, list) and entries else {}
    except json.JSONDecodeError:
        return "error", "the doi.org RA response is not valid JSON"
    if entry.get("RA"):
        return "resolved", (
            f"Crossref returned 404, but doi.org resolved it through the "
            f"registration agency {entry['RA']}"
        )
    return "not_found", (
        "Crossref returned 404 and doi.org holds no registration either "
        "(possible fabrication)"
    )


def check_arxiv(request, arxiv_id, timeout, throttle=None):
    """Resolve an arXiv ID through export.arxiv.org, falling back to the abstract page.

    Returns (status, detail); status is resolved, not_found or error. HostThrottle keeps 3
    seconds between requests to export.arxiv.org, the spacing the arXiv API terms state; an
    API failure (HTTP 429 under load) falls back to a HEAD, then a GET, on
    https://arxiv.org/abs/{id}: 200 counts as resolved, 404 as not_found. The API stays
    the first attempt.
    """
    api = "http://export.arxiv.org/api/query?id_list=" + urllib.parse.quote(
        arxiv_id, safe=""
    )
    api_status, body, _, api_err = request(
        api, timeout, method="GET", throttle=throttle
    )
    if api_status == 200 and body is not None:
        text = body.decode("utf-8", errors="replace")
        m = re.search(
            r"<opensearch:totalResults[^>]*>(\d+)</opensearch:totalResults>", text
        )
        if m and int(m.group(1)) == 0:
            return "not_found", "arXiv holds no such ID (possible fabrication)"
        if "<entry>" in text:
            return "resolved", "resolved through the arXiv API"

    api_detail = f"the arXiv API query failed: {api_err or api_status}"
    abs_url = "https://arxiv.org/abs/" + urllib.parse.quote(arxiv_id, safe="")
    h_status, _, _, h_err = request(abs_url, timeout, method="HEAD", throttle=throttle)
    if h_status == 200:
        return (
            "resolved",
            f"{api_detail}; resolved through the abstract page (HEAD {h_status})",
        )
    if h_status == 404:
        return (
            "not_found",
            f"{api_detail}; the abstract page is 404 (possible fabrication)",
        )

    g_status, _, _, g_err = request(abs_url, timeout, method="GET", throttle=throttle)
    if g_status == 200:
        return "resolved", (
            f"{api_detail}; resolved through the abstract page "
            f"(GET {g_status}, HEAD failed: {h_err})"
        )
    if g_status == 404:
        return (
            "not_found",
            f"{api_detail}; the abstract page is 404 (possible fabrication)",
        )
    return "error", f"{api_detail}; the abstract page also failed: {g_err or g_status}"
