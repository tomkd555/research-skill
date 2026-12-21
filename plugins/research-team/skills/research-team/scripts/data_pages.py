"""data_pages.py - what the providers of data_search.py share.

The HTTP GET, the data page written to pages/ (one data point per line, with the header
check.py and fetch_page.py read), the printed selection with its evidence stubs, and the
query log.
"""

import datetime
import gzip
import json
import os
import urllib.error
import urllib.request

from citation_verifier import cache_name
from fetch_page import _atomic_write
from page_text import wrap_text

USER_AGENT = "research-team-data/3.0 (stdlib urllib; research-team skill)"
TIMEOUT = 60
MAX_BYTES = 80_000_000
STUB_ORDER = (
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
    "value",
    "metric",
    "scope",
    "period",
    "status",
    "originator",
)


class DataError(Exception):
    """The source refused, failed or returned nothing usable."""


class MissingKey(DataError):
    """The provider needs a key the environment does not set."""


def env_key(name, what):
    value = os.environ.get(name, "").strip()
    if not value:
        raise MissingKey(f"{what} needs the environment variable {name}")
    return value


def http_get(url, headers=None, public_url=None):
    """GET a URL. Returns (body bytes, content type). Raises DataError; never shows a key."""
    shown = public_url or url
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": USER_AGENT,
            "Accept-Encoding": "gzip",
            **(headers or {}),
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
            body = resp.read(MAX_BYTES + 1)
            if len(body) > MAX_BYTES:
                raise DataError(
                    f"the answer of {shown} is larger than {MAX_BYTES} bytes"
                )
            if resp.headers.get("Content-Encoding", "").lower() == "gzip":
                body = gzip.decompress(body)
            return body, resp.headers.get_content_type()
    except urllib.error.HTTPError as exc:
        raise DataError(f"GET {shown} failed: HTTP {exc.code}") from None
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        reason = getattr(exc, "reason", exc)
        raise DataError(f"GET {shown} failed: {reason}") from None


def get_json(url, headers=None, public_url=None):
    body, _ = http_get(url, headers, public_url)
    try:
        return json.loads(body.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise DataError(f"{public_url or url} did not return JSON ({exc})") from None


def as_list(x):
    """The API writes a single entry as an object and several as a list."""
    if x is None:
        return []
    return x if isinstance(x, list) else [x]


def text_of(x):
    """The text of a value the API writes either as a string or as {"$": text, "@...": ...}."""
    if isinstance(x, dict):
        return str(x.get("$", ""))
    return "" if x is None else str(x)


def number_text(raw):
    """A numeric string with thousands separators; anything else as it is."""
    s = str(raw).strip()
    sign = "-" if s.startswith("-") else ""
    body = s.lstrip("+-")
    whole, dot, frac = body.partition(".")
    if not whole.isdigit() or (dot and not frac.isdigit()):
        return s
    return sign + f"{int(whole):,}" + (dot + frac if dot else "")


def one_line(text):
    return " ".join(str(text).split())


def write_page(run_dir, url, provider, title, lines, view=None):
    """Write a data page under the cache name of `url`. Returns its path."""
    path = os.path.join(run_dir, "pages", cache_name(url))
    body = "\n".join(wrap_text(one_line(l)).replace("\n", "\n  ") for l in lines)
    header = (
        f"# url: {url}\n# accessed: {datetime.date.today().isoformat()}\n"
        f"# chars: {len(body)}\n# data: {provider}\n# title: {one_line(title)}\n"
        + (f"# view: {view}\n" if view else "")
        + "# One data point per line, written by data_search.py from the API's answer; "
        "a long one continues on indented lines. Quote one whole data point or a part of it.\n\n"
    )
    _atomic_write(path, header + body + "\n")
    return path


def select(points, match, show):
    """The (line number, point) pairs whose line holds every term of `match`, capped at `show`."""
    terms = (match or "").split()
    picked = [
        (n, p)
        for n, p in enumerate(points, 1)
        if all(t.lower() in p["line"].lower() for t in terms)
    ]
    return picked[: max(show, 0)], len(picked)


def stub(point, url, sq):
    """An evidence item for one data point: every field filled but claim and stance."""
    item = {"sq": sq.upper(), "claim": "", "quote": one_line(point["line"]), "url": url}
    item.update(point.get("item", {}))
    item.setdefault("stance", "context")
    return {k: item[k] for k in STUB_ORDER if k in item}


def present(args, run_dir, url, provider, title, points, view=None):
    """Write the page, print the selection and, with --stub, its evidence items."""
    if not points:
        raise DataError("the source returned no data point for this query")
    path = write_page(run_dir, url, provider, title, [p["line"] for p in points], view)
    picked, total = select(points, args.match, args.show)
    print(f"page: {path}")
    print(f"url: {url}")
    print(
        f"{len(points)} lines; {total} match"
        + (f" {args.match!r}" if args.match else "")
    )
    for n, p in picked:
        print(f"{n}: {one_line(p['line'])}")
    if total > len(picked):
        print(
            f"... {total - len(picked)} more; narrow --match or raise --show, or Grep the page"
        )
    if args.stub:
        print(
            "stubs (add claim, set stance, correct the reading where the line says otherwise):"
        )
        for _, p in picked:
            print(json.dumps(stub(p, url, args.stub), ensure_ascii=False))
    return f"{len(points)} lines"


def log_query(run_dir, provider, query, status, url):
    os.makedirs(os.path.join(run_dir, "pages"), exist_ok=True)
    with open(
        os.path.join(run_dir, "pages", "data_log.jsonl"), "a", encoding="utf-8"
    ) as f:
        f.write(
            json.dumps(
                {"provider": provider, "query": query, "status": status, "url": url},
                ensure_ascii=False,
            )
            + "\n"
        )
