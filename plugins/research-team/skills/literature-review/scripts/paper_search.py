#!/usr/bin/env python3
"""paper_search.py - academic literature search over OpenAlex / arXiv / PubMed / Semantic Scholar.

The point of this script is cost. Hitting the academic APIs from an agent means raw API JSON
lands in the model's context and gets re-parsed there. Here the fetching, de-duplication,
ranking and grading happen in Python, and the model sees a compact table; abstracts are pulled
only for the papers it picks.

Standard library only. Uses the network.

    python paper_search.py search "query one" "query two" --db papers.json
    python paper_search.py list --db papers.json --sort velocity --year-from 2025 --top 15
    python paper_search.py related --db papers.json P1 --direction citing --query "limitations"
    python paper_search.py show --db papers.json P1 P3
    python paper_search.py check --db papers.json --evidence evidence.json

search ranks by citation count, so the head of its table is the work everybody already cites.
list prints the same db in another order without changing an id: velocity is citations per
year since publication, recent is newest first. related follows the OpenAlex citation graph
from papers in the db (citing = the papers that cite it, references = the papers it cites,
similar = OpenAlex's related works), folds what it finds into the db and reassigns the ids as
search --merge does; it prints the papers it found and the new id of each seed.

Exit codes: 0 = ok / 1 = check failed / 2 = usage or I/O error, or every source failed in a
search or every seed failed in related (the db is then left as it was). arXiv requests run one
at a time, 3 s apart, and honour Retry-After. Each search prints a "failed sources:" line on
stdout.
"""

import argparse
import concurrent.futures
import contextlib
import datetime
import json
import os
import re
import sys
import threading
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

# OpenAlex routes callers who identify themselves to a faster pool. It is optional, so the
# address is only sent when the user supplies one.
MAILTO = os.environ.get("OPENALEX_MAILTO", "")
UA = "literature-review/1.0 (+https://github.com/tomkd555/research-skill)"
if MAILTO:
    UA += " (mailto:%s)" % MAILTO
TIMEOUT = 30
ARXIV_GAP = 3.0  # arXiv's API terms: one request every three seconds, one connection
RETRY_AFTER_CAP = 30
SOURCES = ("openalex", "arxiv", "pubmed", "semanticscholar")
DEFAULT_SOURCES = ("openalex", "arxiv")


def _configure_stdout():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass


# ---------------------------------------------------------------- http


def _get(url, retries=3):
    """GET with backoff on the throttling and transient status codes."""
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA})
            with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                return resp.read()
        except urllib.error.HTTPError as exc:
            if exc.code in (429, 500, 502, 503, 504) and attempt < retries - 1:
                wait = 2**attempt
                if exc.code in (429, 503):
                    header = (
                        exc.headers.get("Retry-After") if exc.headers else ""
                    ) or ""
                    if header.strip().isdigit():
                        wait = min(int(header), RETRY_AFTER_CAP)
                time.sleep(wait)
                continue
            raise
        except Exception:
            if attempt < retries - 1:
                time.sleep(1)
                continue
            raise
    return b""


_arxiv_lock = threading.Lock()
_arxiv_last = [-1e9]


def _arxiv_get(url):
    """Serialise arXiv requests and keep ARXIV_GAP seconds between them."""
    with _arxiv_lock:
        wait = ARXIV_GAP - (time.monotonic() - _arxiv_last[0])
        if wait > 0:
            time.sleep(wait)
        try:
            return _get(url)
        finally:
            _arxiv_last[0] = time.monotonic()


def _get_json(url, retries=3):
    return json.loads(_get(url, retries) or b"{}")


# ---------------------------------------------------------------- normalisation

_ARXIV_DOI = re.compile(r"^10\.48550/arxiv\.(.+)$", re.I)


def norm_doi(doi):
    if not doi:
        return ""
    return re.sub(r"^https?://(dx\.)?doi\.org/", "", doi.strip().lower())


def norm_title(title):
    folded = unicodedata.normalize("NFKD", title or "").lower()
    return re.sub(r"[^a-z0-9]+", "", folded)


def norm_text(text):
    return (
        re.sub(r"\s+", " ", unicodedata.normalize("NFKC", text or "")).strip().lower()
    )


def from_inverted_index(index):
    """OpenAlex ships abstracts as {word: [positions]}; put the words back in order."""
    if not index:
        return ""
    positions = [(pos, word) for word, spots in index.items() for pos in spots]
    positions.sort()
    return " ".join(word for _, word in positions)


def record(**kw):
    rec = {
        "title": "",
        "authors": [],
        "year": None,
        "venue": "",
        "doi": "",
        "arxiv_id": "",
        "pmid": "",
        "openalex": "",
        "citations": 0,
        "is_preprint": False,
        "abstract": "",
        "oa_url": "",
        "sources": [],
    }
    rec.update(kw)
    rec["doi"] = norm_doi(rec["doi"])
    match = _ARXIV_DOI.match(rec["doi"])
    if match and not rec["arxiv_id"]:
        rec["arxiv_id"] = match.group(1)
    return rec


def grade(rec):
    """A = peer-reviewed with a DOI, B = preprint, C = neither established."""
    if rec["is_preprint"]:
        return "B"
    if rec["doi"]:
        return "A"
    return "C"


def canonical_url(rec):
    if rec["doi"] and not _ARXIV_DOI.match(rec["doi"]):
        return "https://doi.org/" + rec["doi"]
    if rec["arxiv_id"]:
        return "https://arxiv.org/abs/" + rec["arxiv_id"]
    if rec["doi"]:
        return "https://doi.org/" + rec["doi"]
    if rec["pmid"]:
        return "https://pubmed.ncbi.nlm.nih.gov/" + rec["pmid"] + "/"
    return rec["oa_url"]


# ---------------------------------------------------------------- sources


def fetch_openalex(query, limit, year_from):
    url = (
        "https://api.openalex.org/works?search="
        + urllib.parse.quote(query)
        + "&per-page=%d" % limit
    )
    if MAILTO:
        url += "&mailto=" + urllib.parse.quote(MAILTO)
    if year_from:
        url += "&filter=publication_year:>%d" % (year_from - 1)
    return [openalex_record(work) for work in _get_json(url).get("results", [])]


def openalex_record(work):
    loc = (work.get("primary_location") or {}).get("source") or {}
    return record(
        title=work.get("display_name") or "",
        authors=[
            a["author"]["display_name"]
            for a in work.get("authorships", [])[:5]
            if a.get("author")
        ],
        year=work.get("publication_year"),
        venue=loc.get("display_name") or "",
        doi=work.get("doi") or "",
        openalex=(work.get("id") or "").rsplit("/", 1)[-1],
        citations=work.get("cited_by_count") or 0,
        is_preprint=work.get("type") == "preprint" or loc.get("type") == "repository",
        abstract=from_inverted_index(work.get("abstract_inverted_index")),
        oa_url=(work.get("open_access") or {}).get("oa_url") or "",
        sources=["openalex"],
    )


RELATED_FILTERS = {"citing": "cites", "references": "cited_by", "similar": "related_to"}


def openalex_id(rec):
    """The OpenAlex work id of a db record: the stored one, else looked up by DOI or arXiv id."""
    if rec.get("openalex"):
        return rec["openalex"]
    doi = rec.get("doi") or (
        "10.48550/arxiv." + re.sub(r"v\d+$", "", rec["arxiv_id"])
        if rec.get("arxiv_id")
        else ""
    )
    if not doi:
        return ""
    url = "https://api.openalex.org/works/doi:" + urllib.parse.quote(doi) + "?select=id"
    if MAILTO:
        url += "&mailto=" + urllib.parse.quote(MAILTO)
    return (_get_json(url).get("id") or "").rsplit("/", 1)[-1]


def fetch_related(work_id, direction, limit, year_from, query, sort):
    """The works on one side of a work in the OpenAlex citation graph."""
    filters = ["%s:%s" % (RELATED_FILTERS[direction], work_id)]
    if year_from:
        filters.append("publication_year:>%d" % (year_from - 1))
    url = (
        "https://api.openalex.org/works?filter="
        + urllib.parse.quote(",".join(filters), safe=":,>")
        + "&per-page=%d" % limit
    )
    if query:
        url += "&search=" + urllib.parse.quote(query)
    else:  # with a search term OpenAlex orders by relevance
        url += "&sort=" + (
            "publication_date:desc" if sort == "recent" else "cited_by_count:desc"
        )
    if MAILTO:
        url += "&mailto=" + urllib.parse.quote(MAILTO)
    return [openalex_record(work) for work in _get_json(url).get("results", [])]


def fetch_arxiv(query, limit, year_from):
    url = (
        "https://export.arxiv.org/api/query?search_query=all:"
        + urllib.parse.quote(query)
        + "&max_results=%d" % limit
    )
    ns = {"a": "http://www.w3.org/2005/Atom", "ar": "http://arxiv.org/schemas/atom"}
    root = ET.fromstring(_arxiv_get(url))
    out = []
    for entry in root.findall("a:entry", ns):
        arxiv_url = entry.findtext("a:id", default="", namespaces=ns)
        arxiv_id = re.sub(r"^.*/abs/", "", arxiv_url)
        published = entry.findtext("a:published", default="", namespaces=ns)
        year = int(published[:4]) if published[:4].isdigit() else None
        if year_from and year and year < year_from:
            continue
        journal_ref = entry.findtext("ar:journal_ref", default="", namespaces=ns) or ""
        out.append(
            record(
                title=" ".join(
                    (entry.findtext("a:title", default="", namespaces=ns) or "").split()
                ),
                authors=[
                    a.findtext("a:name", default="", namespaces=ns)
                    for a in entry.findall("a:author", ns)[:5]
                ],
                year=year,
                venue=journal_ref or "arXiv",
                doi=entry.findtext("ar:doi", default="", namespaces=ns) or "",
                arxiv_id=arxiv_id,
                is_preprint=not journal_ref,
                abstract=" ".join(
                    (
                        entry.findtext("a:summary", default="", namespaces=ns) or ""
                    ).split()
                ),
                oa_url="https://arxiv.org/pdf/" + re.sub(r"v\d+$", "", arxiv_id),
                sources=["arxiv"],
            )
        )
    return out


def fetch_pubmed(query, limit, year_from):
    base = "https://eutils.ncbi.nlm.nih.gov/entrez/eutils/"
    term = urllib.parse.quote(query)
    if year_from:
        term += urllib.parse.quote(' AND ("%d"[PDAT] : "3000"[PDAT])' % year_from)
    ids = (
        _get_json(
            base
            + "esearch.fcgi?db=pubmed&retmode=json&retmax=%d&term=%s" % (limit, term)
        )
        .get("esearchresult", {})
        .get("idlist", [])
    )
    if not ids:
        return []
    joined = ",".join(ids)
    summaries = _get_json(
        base + "esummary.fcgi?db=pubmed&retmode=json&id=" + joined
    ).get("result", {})
    abstracts = _pubmed_abstracts(base, joined)
    out = []
    for pmid in ids:
        item = summaries.get(pmid)
        if not item:
            continue
        articleids = {
            a.get("idtype"): a.get("value") for a in item.get("articleids", [])
        }
        pubdate = item.get("pubdate") or ""
        out.append(
            record(
                title=item.get("title") or "",
                authors=[
                    a.get("name") for a in item.get("authors", [])[:5] if a.get("name")
                ],
                year=int(pubdate[:4]) if pubdate[:4].isdigit() else None,
                venue=item.get("fulljournalname") or item.get("source") or "",
                doi=articleids.get("doi") or "",
                pmid=pmid,
                is_preprint="Preprint" in (item.get("pubtype") or []),
                abstract=abstracts.get(pmid, ""),
                sources=["pubmed"],
            )
        )
    return out


def _pubmed_abstracts(base, joined_ids):
    """esummary carries no abstract, so efetch them in one call."""
    try:
        xml = _get(
            base + "efetch.fcgi?db=pubmed&retmode=xml&rettype=abstract&id=" + joined_ids
        )
        articles = list(ET.fromstring(xml).iter("PubmedArticle"))
    except Exception:
        return {}
    out = {}
    for article in articles:
        pmid = article.findtext(".//PMID") or ""
        parts = [(t.text or "").strip() for t in article.iter("AbstractText")]
        if pmid:
            out[pmid] = " ".join(p for p in parts if p)
    return out


def fetch_semanticscholar(query, limit, year_from):
    """Optional. Without an API key this throttles hard; a failure degrades to no results."""
    fields = "title,year,venue,authors,citationCount,externalIds,abstract,openAccessPdf,publicationTypes"
    url = (
        "https://api.semanticscholar.org/graph/v1/paper/search?query="
        + urllib.parse.quote(query)
        + "&limit=%d&fields=%s" % (limit, fields)
    )
    if year_from:
        url += "&year=%d-" % year_from
    try:
        data = _get_json(url, retries=4)
    except Exception as exc:
        print("warn: semanticscholar unavailable (%s)" % exc, file=sys.stderr)
        return []
    out = []
    for paper in data.get("data") or []:
        ext = paper.get("externalIds") or {}
        out.append(
            record(
                title=paper.get("title") or "",
                authors=[
                    a.get("name")
                    for a in (paper.get("authors") or [])[:5]
                    if a.get("name")
                ],
                year=paper.get("year"),
                venue=paper.get("venue") or "",
                doi=ext.get("DOI") or "",
                arxiv_id=ext.get("ArXiv") or "",
                citations=paper.get("citationCount") or 0,
                is_preprint=not paper.get("venue") and bool(ext.get("ArXiv")),
                abstract=paper.get("abstract") or "",
                oa_url=(paper.get("openAccessPdf") or {}).get("url") or "",
                sources=["semanticscholar"],
            )
        )
    return out


FETCHERS = {
    "openalex": fetch_openalex,
    "arxiv": fetch_arxiv,
    "pubmed": fetch_pubmed,
    "semanticscholar": fetch_semanticscholar,
}


# ---------------------------------------------------------------- merge


def dedup_keys(rec):
    keys = []
    if rec["doi"]:
        keys.append("doi:" + rec["doi"])
    if rec["arxiv_id"]:
        keys.append("arxiv:" + re.sub(r"v\d+$", "", rec["arxiv_id"].lower()))
    title = norm_title(rec["title"])
    if len(title) > 15:
        keys.append("title:" + title)
    return keys


def merge_into(target, other):
    if len(other["abstract"]) > len(target["abstract"]):
        target["abstract"] = other["abstract"]
    target["citations"] = max(target["citations"], other["citations"])
    for field in ("title", "venue", "doi", "arxiv_id", "pmid", "openalex", "oa_url"):
        if not target.get(field) and other.get(
            field
        ):  # a db written before 2.1 has no openalex
            target[field] = other[field]
    # A journal DOI replaces the DOI that DataCite assigns to an arXiv preprint.
    if (
        _ARXIV_DOI.match(target["doi"])
        and other["doi"]
        and not _ARXIV_DOI.match(other["doi"])
    ):
        target["doi"] = other["doi"]
    if not target["year"]:
        target["year"] = other["year"]
    if not target["authors"]:
        target["authors"] = other["authors"]
    # A record that any source calls published outranks a preprint listing of the same work.
    target["is_preprint"] = target["is_preprint"] and other["is_preprint"]
    for src in other["sources"]:
        if src not in target["sources"]:
            target["sources"].append(src)
    return target


def merge_all(records, existing=None):
    """Fold duplicates found across queries and sources into one record each."""
    index, merged = {}, []
    for rec in (existing or []) + records:
        keys = dedup_keys(rec)
        hits = []
        for k in keys:
            if k in index and index[k] not in hits:
                hits.append(index[k])
        if not hits:
            merged.append(rec)
            hit = rec
        else:
            hit = hits[0]
            merge_into(hit, rec)
            # A record that matches two earlier ones joins them.
            for extra in hits[1:]:
                merge_into(hit, extra)
                merged.remove(extra)
        # Index every key the record carried too, since merging may drop its DOI.
        for key in dedup_keys(hit) + keys:
            index[key] = hit
        if (
            len(hits) > 1
        ):  # keys indexed earlier for a joined record may be gone from its dedup_keys
            for key, val in index.items():
                if any(val is extra for extra in hits[1:]):
                    index[key] = hit
    return merged


def rank(records, min_citations=0):
    kept = [r for r in records if r["citations"] >= min_citations]
    kept.sort(key=lambda r: (-r["citations"], -(r["year"] or 0), r["title"]))
    return kept


def velocity(rec, this_year):
    """Citations per year since publication; the publication year counts as one year."""
    return rec["citations"] / max(this_year - (rec["year"] or this_year) + 1, 1)


def number(papers):
    for num, rec in enumerate(papers, 1):
        rec["id"] = "P%d" % num
        rec["grade"] = grade(rec)
        rec["url"] = canonical_url(rec)
    return papers


def write_db(path, queries, papers):
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump(
            {"queries": queries, "count": len(papers), "papers": papers},
            fh,
            ensure_ascii=False,
            indent=2,
        )


# ---------------------------------------------------------------- commands


def cmd_search(args):
    sources = [s for s in (args.source.split(",") if args.source else DEFAULT_SOURCES)]
    for src in sources:
        if src not in FETCHERS:
            _die("unknown source: %s (choose from %s)" % (src, ",".join(SOURCES)))

    jobs = [(src, q) for src in sources for q in args.query]
    collected, failures, failed = [], [], set()
    with concurrent.futures.ThreadPoolExecutor(max_workers=6) as pool:
        futures = {
            pool.submit(FETCHERS[src], q, args.limit, args.year_from): (src, q)
            for src, q in jobs
        }
        # Submission order keeps de-duplication independent of which request finishes first.
        for future, (src, query) in futures.items():
            try:
                collected.extend(future.result())
            except Exception as exc:
                failures.append("%s / %r: %s" % (src, query, exc))
                failed.add(src)

    for line in failures:
        print("warn: " + line, file=sys.stderr)
    print("failed sources: " + (", ".join(sorted(failed)) or "none"))
    if jobs and len(failures) == len(jobs):
        return 2

    existing, prior_queries = [], []
    if args.merge:
        try:
            with contextlib.suppress(FileNotFoundError):
                with open(args.db, encoding="utf-8") as fh:
                    old = json.load(fh)
                existing = old.get("papers", [])
                prior_queries = old.get("queries", [])
                for rec in existing:
                    rec.pop("id", None)
                    rec.pop("grade", None)
                    rec.pop("url", None)
        except json.JSONDecodeError as exc:
            _die("cannot read %s: %s" % (args.db, exc))

    merged = merge_all(collected, existing)
    known = set(
        map(id, existing)
    )  # the threshold screens what this search found; db papers stay
    papers = number(
        rank(
            [
                r
                for r in merged
                if id(r) in known or r["citations"] >= args.min_citations
            ]
        )
    )
    write_db(
        args.db,
        prior_queries + [{"query": q, "sources": sources} for q in args.query],
        papers,
    )

    print(format_table(papers))
    print(
        "\n%d papers -> %s  (abstracts: %s of %d)"
        % (len(papers), args.db, sum(1 for p in papers if p["abstract"]), len(papers))
    )


def format_table(papers):
    header = "%-5s %-5s %-6s %-2s %-20s %s" % (
        "ID",
        "YEAR",
        "CITES",
        "G",
        "VENUE",
        "TITLE",
    )
    rows = [header, "-" * 110]
    for rec in papers:
        rows.append(
            "%-5s %-5s %-6s %-2s %-20s %s%s"
            % (
                rec["id"],
                rec["year"] or "-",
                rec["citations"],
                rec["grade"],
                _clip(rec["venue"] or "-", 20),
                _clip(rec["title"], 58),
                "" if rec["abstract"] else "  [no-abstract]",
            )
        )
    return "\n".join(rows)


def _clip(text, width):
    text = " ".join((text or "").split())
    return text if len(text) <= width else text[: width - 1] + "…"


def cmd_list(args):
    """Print the db in another order. No id changes and nothing is written."""
    papers = _load_db(args.db)["papers"]
    this_year = datetime.date.today().year
    if args.year_from:
        papers = [p for p in papers if (p["year"] or 0) >= args.year_from]
    if args.sort == "velocity":
        papers = sorted(
            papers,
            key=lambda r: (-velocity(r, this_year), -(r["year"] or 0), r["title"]),
        )
    elif args.sort == "recent":
        papers = sorted(
            papers, key=lambda r: (-(r["year"] or 0), -r["citations"], r["title"])
        )
    total = len(papers)
    if args.top:
        papers = papers[: args.top]
    print(format_table(papers))
    print(
        "\n%d of %d papers, sorted by %s%s"
        % (
            len(papers),
            total,
            args.sort,
            ", from %d" % args.year_from if args.year_from else "",
        )
    )


def cmd_related(args):
    """Follow the citation graph from papers in the db and fold the result into the db."""
    db = _load_db(args.db)
    existing = db["papers"]
    by_id = {p["id"]: p for p in existing}
    missing = [i for i in args.ids if i not in by_id]
    if missing:
        _die("not in %s: %s" % (args.db, ", ".join(missing)))

    collected, failures = [], []
    for pid in args.ids:
        seed = by_id[pid]
        try:
            work_id = openalex_id(seed)
            if not work_id:
                failures.append(
                    "%s: no OpenAlex record (no DOI or arXiv id to look it up by)" % pid
                )
                continue
            seed["openalex"] = work_id
            collected.extend(
                fetch_related(
                    work_id,
                    args.direction,
                    args.limit,
                    args.year_from,
                    args.query,
                    args.sort,
                )
            )
        except Exception as exc:
            failures.append("%s: %s" % (pid, exc))
    for line in failures:
        print("warn: " + line, file=sys.stderr)
    print(
        "failed seeds: " + (", ".join(f.split(":", 1)[0] for f in failures) or "none")
    )
    if len(failures) == len(args.ids):
        return 2

    # the same object stays in the merged list, so a seed and a known paper are found again by identity
    seeds = [by_id[pid] for pid in args.ids]
    known = set(map(id, existing))
    for rec in existing:
        rec.pop("id", None)
        rec.pop("grade", None)
        rec.pop("url", None)
    merged = merge_all(collected, existing)
    found = [r for r in merged if id(r) not in known]
    found_keys = {k for r in collected for k in dedup_keys(r)}
    already = [
        r
        for r in merged
        if id(r) in known
        and not any(r is s for s in seeds)
        and found_keys.intersection(dedup_keys(r))
    ]
    papers = number(rank(merged))
    entry = {"related": args.ids, "direction": args.direction}
    if args.query:
        entry["query"] = args.query
    write_db(args.db, db.get("queries", []) + [entry], papers)

    shown = sorted(found + already, key=lambda r: int(r["id"][1:]))
    print(format_table(shown))
    print(
        "\n%d papers %s %s: %d new, %d already in the db -> %s (%d papers)"
        % (
            len(shown),
            args.direction,
            ", ".join(args.ids),
            len(found),
            len(already),
            args.db,
            len(papers),
        )
    )
    print(
        "ids were reassigned; seeds: "
        + ", ".join(
            "%s is now %s" % (pid, seed.get("id", "merged into another record"))
            for pid, seed in zip(args.ids, seeds)
        )
    )


def cmd_show(args):
    papers = {p["id"]: p for p in _load_db(args.db)["papers"]}
    missing = [i for i in args.ids if i not in papers]
    if missing:
        _die("not in %s: %s" % (args.db, ", ".join(missing)))
    for pid in args.ids:
        rec = papers[pid]
        print("### %s  [%s]" % (rec["id"], rec["grade"]))
        print("title:    %s" % rec["title"])
        print("authors:  %s" % ", ".join(rec["authors"]))
        print(
            "venue:    %s (%s)  citations: %d  preprint: %s"
            % (
                rec["venue"] or "-",
                rec["year"] or "-",
                rec["citations"],
                rec["is_preprint"],
            )
        )
        print("url:      %s" % rec["url"])
        if rec["oa_url"]:
            print("fulltext: %s" % rec["oa_url"])
        print("abstract: %s" % (rec["abstract"] or "(not provided by the source APIs)"))
        print()


def cmd_check(args):
    """Every claim must point at a paper in the db, and every quote must be in that paper."""
    papers = {p["id"]: p for p in _load_db(args.db)["papers"]}
    try:
        with open(args.evidence, encoding="utf-8") as fh:
            evidence = json.load(fh)
    except (OSError, json.JSONDecodeError) as exc:
        _die("cannot read %s: %s" % (args.evidence, exc))
    if isinstance(evidence, dict):
        evidence = evidence.get("evidence", [])

    problems, unverifiable = [], 0
    for item in evidence:
        eid = item.get("id", "?")
        pid = item.get("paper")
        rec = papers.get(pid)
        if rec is None:
            problems.append("%s: paper %r is not in %s" % (eid, pid, args.db))
            continue
        quote = item.get("quote") or ""
        if not quote:
            problems.append("%s: no quote" % eid)
            continue
        if item.get("quote_source") == "fulltext":
            unverifiable += 1
            continue
        if norm_text(quote) not in norm_text(rec["abstract"]):
            problems.append("%s: quote is not in %s's abstract" % (eid, pid))

    for line in problems:
        print("FAIL " + line)
    print(
        "checked %d evidence units: %d FAIL, %d fulltext quotes (verify by hand)"
        % (len(evidence), len(problems), unverifiable)
    )
    return 1 if problems else 0


def _load_db(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except FileNotFoundError:
        _die("no such db: %s" % path)
    except (OSError, json.JSONDecodeError) as exc:
        _die("cannot read %s: %s" % (path, exc))


def _die(message):
    print(message, file=sys.stderr)
    sys.exit(2)


def main(argv=None):
    _configure_stdout()
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_search = sub.add_parser(
        "search", help="search the academic APIs and write a paper db"
    )
    p_search.add_argument(
        "query", nargs="+", help="one or more queries, run in parallel"
    )
    p_search.add_argument("--db", default="papers.json")
    p_search.add_argument(
        "--source",
        help="comma separated: "
        + ",".join(SOURCES)
        + " (default: "
        + ",".join(DEFAULT_SOURCES)
        + ")",
    )
    p_search.add_argument(
        "--limit", type=int, default=20, help="results per query per source"
    )
    p_search.add_argument("--year-from", type=int, default=0)
    p_search.add_argument("--min-citations", type=int, default=0)
    p_search.add_argument(
        "--merge",
        action="store_true",
        help="fold into an existing db (snowballing); ids are reassigned",
    )
    p_search.set_defaults(func=cmd_search)

    p_list = sub.add_parser(
        "list", help="print the db in another order; ids stay as they are"
    )
    p_list.add_argument("--db", default="papers.json")
    p_list.add_argument(
        "--sort",
        choices=("citations", "velocity", "recent"),
        default="velocity",
        help="velocity = citations per year since publication (default)",
    )
    p_list.add_argument("--year-from", type=int, default=0)
    p_list.add_argument(
        "--top", type=int, default=0, help="print the first N rows only"
    )
    p_list.set_defaults(func=cmd_list)

    p_rel = sub.add_parser(
        "related", help="follow the OpenAlex citation graph from db papers"
    )
    p_rel.add_argument("ids", nargs="+", help="seed papers, by db id")
    p_rel.add_argument("--db", default="papers.json")
    p_rel.add_argument(
        "--direction",
        choices=tuple(RELATED_FILTERS),
        default="citing",
        help="citing = papers that cite the seed (default), references = papers "
        "it cites, similar = OpenAlex related works",
    )
    p_rel.add_argument(
        "--query", help="keep only the related papers that match this search"
    )
    p_rel.add_argument(
        "--sort",
        choices=("cited", "recent"),
        default="cited",
        help="order of the related papers when no --query is given",
    )
    p_rel.add_argument("--limit", type=int, default=20, help="results per seed")
    p_rel.add_argument("--year-from", type=int, default=0)
    p_rel.set_defaults(func=cmd_related)

    p_show = sub.add_parser("show", help="print full records incl. abstracts")
    p_show.add_argument("ids", nargs="+")
    p_show.add_argument("--db", default="papers.json")
    p_show.set_defaults(func=cmd_show)

    p_check = sub.add_parser(
        "check", help="verify evidence quotes against the paper db"
    )
    p_check.add_argument("--db", default="papers.json")
    p_check.add_argument("--evidence", required=True)
    p_check.set_defaults(func=cmd_check)

    args = parser.parse_args(argv)
    return args.func(args) or 0


if __name__ == "__main__":
    sys.exit(main())
