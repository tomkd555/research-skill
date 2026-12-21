#!/usr/bin/env python3
"""check.py - lint collector files and merge them into evidence.jsonl (research-team 3.0).

Used in research-team Step 2 (collectors lint their own file) and Step 3.1 (the lead merges
every collector file, assigns evidence ids and checks each item). Standard library only; the
merge uses the network through citation_verifier unless --offline is given.

Examples:
    python check.py --run-dir research/20261024-topic --lint research/20261024-topic/collect/SQ1_web.jsonl
    python check.py --run-dir research/20261024-topic
    python check.py --run-dir research/20261024-topic --only SQ3
    python check.py --run-dir research/20261024-topic --offline
    python check.py --run-dir research/20261024-topic --append research/20261024-topic/claims/opposing.jsonl

Output (merge): evidence.jsonl (each item plus "id" and "check"), digests/SQ{n}.md (the passing
and warn items, each quote with up to 400 characters of context from the cached page; a paper
item with its abstract, printed once per paper; a study item with its "Study:" line; a figure
item with its "Figure:" line) and
gaps.json ({"empty_sq": [...], "failed": [{"id", "reason"}]}). The stdout summary is capped at
40 lines. --only SQ3 re-runs the merge for that sub-question: its old items are replaced, the
new ones take ids after the current maximum, and every other item keeps its id.

--append FILE (Step 6) checks the items of FILE, adds them after the highest id, rewrites the
digests of their sub-questions and prints one line per new id; every earlier id stays. An
item that failed in an earlier --append run is checked again under its id. It exits 1 when an
added item fails.
The merge sets each item's cluster: a paper's DOI or arXiv id, the account on a platform host
when the collector left the URL's domain, any other collector value as it is. Figure items
that name the same originator then share one cluster, so a figure reprinted by several
publishers counts as one independent source.
A web or local quote passes when it appears verbatim in the page body; it may differ only in
whitespace, typographic quotes, dashes, soft hyphens and zero-width characters.
--lint prints one "N items, M failing" line to stderr; stdout holds the "line k:" failures and,
for a misnamed file, one "file NAME:" line.
A collect/SQ*_*.jsonl file whose name is not SQ{n}_web.jsonl, SQ{n}_academic.jsonl or
SQ{n}_data.jsonl, and an item whose sq differs from its file name, are failures. --only is
case-insensitive.
A study item is one with paper, doi or arxiv_id set. --lint fails a study item that lacks
design, basis or role (the collector's reading of the study); the merge and --append keep
such an item and its digest entry says the reading is missing.
A figure item is one of kind figure or estimate that is not a study. --lint fails a figure
item that lacks value, metric, scope, period, status or originator, and any item whose value
is not inside its quote; the merge and --append keep such an item, its digest entry says the
reading is missing, and it stays out of facts.md.

Exit codes: --lint 0 = clean / 1 = at least one failing item; merge 0 = done (items may have
failed) / 2 = usage or I/O error
"""

import argparse
import contextlib
import glob
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(
    0,
    os.path.join(
        os.path.dirname(os.path.dirname(HERE)), "literature-review", "scripts"
    ),
)

import citation_verifier as cv  # noqa: E402
import triage_sources as ts  # noqa: E402
from collector_digest import write_digest  # noqa: E402
from collector_item import data_provider, has_figure_reading, is_figure  # noqa: E402
from collector_lint import (  # noqa: E402
    FILE_RE,
    SOURCES,
    file_sq_error,
    lint_item,
    read_jsonl,
    run_lint,
)

MAX_LINES = 40


def _configure_stdout():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass


def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, json.JSONDecodeError):
        return default


def collector_files(run_dir, only):
    """Return (collector files in merge order, names of SQ*_*.jsonl files that fail FILE_RE)."""
    found, bad = [], []
    for path in glob.glob(os.path.join(run_dir, "collect", "SQ*_*.jsonl")):
        m = FILE_RE.match(os.path.basename(path))
        if not m:
            bad.append(os.path.basename(path))
        elif only is None or f"SQ{m.group(1)}" == only:
            found.append((int(m.group(1)), SOURCES.index(m.group(2)), path))
    return [p for _, _, p in sorted(found)], sorted(bad)


HOSTNAME = re.compile(r"[a-z0-9-]+(\.[a-z0-9-]+)+$")


def item_cluster(item):
    """The item's independence cluster: a paper by its arXiv id or DOI; a cluster the collector
    left at the URL's domain refined to the account on platform hosts; a bare host name
    reduced to its registrable domain; any other value kept.
    """
    arxiv = str(item.get("arxiv_id") or "").strip().lower()
    doi = str(item.get("doi") or "").strip().lower()
    if not arxiv and doi.startswith(
        "10.48550/arxiv."
    ):  # the DOI DataCite gives an arXiv preprint
        arxiv = doi[len("10.48550/arxiv.") :]
    if arxiv:
        return "arxiv:" + re.sub(r"v\d+$", "", arxiv)
    if doi:
        return "doi:" + doi
    cluster = item.get("cluster")
    if not isinstance(cluster, str):
        return cluster
    if cluster == ts.registrable_domain(item["url"]):
        return ts.origin(item["url"])
    host = re.sub(r"^https?://", "", cluster.strip().lower()).rstrip("/")
    if HOSTNAME.match(host):  # "www.fsa.go.jp" and "fsa.go.jp" are one origin
        return ts.origin("https://" + host)
    return cluster


CORPORATE_WORDS = re.compile(
    r"\b(inc|incorporated|corp|corporation|co|company|ltd|limited|llc|plc|gmbh|ag|sa|kk|"
    r"holdings|group)\b|株式会社|有限会社|合同会社|ホールディングス|グループ"
)


def originator_key(name):
    """A name reduced to what identifies the organisation: case, spacing, punctuation and the
    corporate form dropped."""
    text = cv.normalize_text(str(name)).lower()
    text = CORPORATE_WORDS.sub(" ", text)
    return re.sub(r"[\W_]+", "", text)


NO_ORIGINATOR = frozenset(("notstated", "unknown", "unnamed", "none", "na"))
# A bracket beside an originator's name holds its other name or a remark on how it was read.
NOT_A_NAME = re.compile(
    r"\s*(reported|via|read|said|cited|quoted|as|per|from|according|based|in|for|the|its|"
    r"self|see|not|an?)\b|.*\d",
    re.I,
)


def originator_keys(name):
    """The keys an originator answers to: its name up to the first comma, and each name given
    in brackets beside it ("Fuji Keizai (富士経済)" and "富士経済 (Fuji Keizai)" share both); a
    bracket that holds a remark ("reported by ...") is no name. "not stated" is no originator
    and gives none."""
    text = cv.normalize_text(str(name))
    parts = [re.split(r"[(（]", text)[0].split(",")[0]]
    parts += [
        part
        for part in re.findall(r"[(（]([^()（）]*)[)）]", text)
        if not NOT_A_NAME.match(part)
    ]
    keys = {originator_key(part) for part in parts}
    if keys & NO_ORIGINATOR:
        return set()
    return {key for key in keys if key}


def unify_originators(items):
    """Give the figure items that name one originator one cluster.

    The cluster is that of the item the originator published itself (publisher and originator
    agree), else that of the first item, so reprints of one estimate count once.
    """
    figures = [
        (it, originator_keys(it["originator"]))
        for it in items
        if is_figure(it)
        and has_figure_reading(it)
        and isinstance(it.get("cluster"), str)
    ]
    groups = []
    for it, keys in figures:
        if not keys:
            continue
        joined = [group for group in groups if group["keys"] & keys]
        merged = {"keys": set(keys), "items": [it]}
        for group in joined:
            merged["keys"] |= group["keys"]
            merged["items"] = group["items"] + merged["items"]
            groups.remove(group)
        groups.append(merged)
    for group in groups:
        members = sorted(group["items"], key=items.index)
        if len({it["cluster"] for it in members}) < 2:
            continue
        own = [
            it
            for it in members
            if originator_keys(it.get("publisher", "")) & group["keys"]
        ]
        cluster = (own or members)[0]["cluster"]
        for it in members:
            it["cluster"] = cluster


def check_items(run_dir, items, offline, dbs):
    """Attach item['check'] to every item: lint first, then one citation_verifier pass.

    The verifier sees each distinct URL once (reachability, empty quote) and each distinct
    DOI/arXiv pair once; the quote match comes from the lint's cached-page match. A page that
    data_search.py wrote is an API response held in the cache, so its URL is not requested
    again (a keyed API would refuse the request without its key).
    """
    records, pending = {}, []
    for it in items:
        reason, qm = lint_item(run_dir, it, dbs)
        if reason:
            it["check"] = {
                "status": "fail",
                "quote_match": qm or "n/a",
                "detail": reason,
            }
            continue
        keys = []
        provider = None if it.get("paper") else data_provider(run_dir, it["url"])
        if provider:
            it["data"] = provider
        elif not it.get("paper"):  # a paper item has no page to reach
            keys.append("U:" + it["url"])
            records.setdefault(keys[-1], {"url": it["url"]})
        if it.get("doi") or it.get("arxiv_id"):
            keys.append(f"D:{it.get('doi')}|{it.get('arxiv_id')}")
            records.setdefault(
                keys[-1],
                {"url": "", "doi": it.get("doi"), "arxiv_id": it.get("arxiv_id")},
            )
        pending.append((it, qm, keys))
    results = {}
    if records:
        recs = [
            {"id": k, "verbatim_quote": "", "source": src} for k, src in records.items()
        ]
        out = cv.run(
            {"evidence": recs},
            None,
            cv.DEFAULT_TIMEOUT,
            offline,
            pages_dir=os.path.join(run_dir, "pages"),
        )
        results = {r["id"]: r for r in out["results"]}
    for it, qm, keys in pending:
        sev = "PASS"
        for k in keys:
            sev = cv.bump(sev, results[k]["severity"])
        # the pass sends an empty quote; the lint already matched the real one
        detail = " / ".join(
            re.sub(r"( / )?quote: no verbatim_quote", "", results[k]["detail"])
            for k in keys
        ) or (
            f"data page ({it['data']}) matched in the cache"
            if it.get("data")
            else "paper abstract matched"
        )
        it["check"] = {
            "status": {"PASS": "pass", "WARN": "warn", "CRITICAL": "fail"}[sev],
            "quote_match": qm,
            "detail": detail,
        }


def append(run_dir, path, offline):
    """Add the items of FILE to evidence.jsonl after the current maximum id; others keep theirs.

    An item already in evidence.jsonl (same url and quote) is skipped, so a rerun adds nothing;
    one that failed there is checked again under its id, so a corrected item can pass.
    """
    ev_path = os.path.join(run_dir, "evidence.jsonl")
    everything = [it for _, it, _ in read_jsonl(ev_path) if it]

    def key(it):
        return str(it.get("url")), str(it.get("quote"))

    failed_at = {
        key(it): n
        for n, it in enumerate(everything)
        if (it.get("check") or {}).get("status") == "fail"
    }
    seen = {key(it) for it in everything} - set(failed_at)
    next_id = max([int(it["id"][1:]) for it in everything] + [0]) + 1
    new, lines = [], []
    for k, item, err in read_jsonl(path):
        if err:
            lines.append(f"line {k}: {err}")
            continue
        if key(item) in failed_at:
            n = failed_at.pop(key(item))
            item["id"] = everything[n]["id"]
            everything[n] = item
        elif key(item) not in seen:
            item["id"] = f"E{next_id}"
            next_id += 1
            everything.append(item)
        else:
            continue
        seen.add(key(item))
        new.append(item)
    check_items(run_dir, new, offline, {})
    for it in new:
        if isinstance(it.get("url"), str):
            it["cluster"] = item_cluster(it)
    unify_originators(everything)
    with open(ev_path, "w", encoding="utf-8") as f:
        for it in everything:
            f.write(json.dumps(it, ensure_ascii=False) + "\n")
    for sq in dict.fromkeys(
        it.get("sq") for it in new if isinstance(it.get("sq"), str)
    ):
        write_digest(run_dir, sq, [it for it in everything if it.get("sq") == sq])
    lines += [
        f"{it['id']} {it['check']['status']}: {it['check']['detail'][:160]}"
        for it in new
    ]
    print("\n".join(lines) or "nothing new to add")
    return (
        1
        if any(it["check"]["status"] == "fail" for it in new)
        or any(l.startswith("line ") for l in lines)
        else 0
    )


def collect_items(files, next_id):
    """Read the collector files into items with fresh ids. Returns (items, shape failures)."""
    items, shape_fail = [], []
    for path in files:
        for k, item, err in read_jsonl(path):
            if err:
                shape_fail.append((os.path.basename(path), k, err))
                continue
            err = file_sq_error(path, item)
            if err:
                shape_fail.append((os.path.basename(path), k, err))
                continue
            item["id"] = f"E{next_id}"
            next_id += 1
            items.append(item)
    return items, shape_fail


def sub_question_ids(run_dir):
    """The SQ ids of the collector files and of the brief, in numeric order."""
    nums = {
        m.group(1)
        for m in (
            FILE_RE.match(os.path.basename(p))
            for p in glob.glob(os.path.join(run_dir, "collect", "SQ*_*.jsonl"))
        )
        if m
    }
    with contextlib.suppress(OSError):
        with open(os.path.join(run_dir, "brief.md"), encoding="utf-8") as f:
            nums |= set(re.findall(r"^\s*-\s*SQ(\d+):", f.read(), re.M))
    return [f"SQ{n}" for n in sorted(nums, key=int)]


def failed_entries(run_dir, ordered, shape_fail, bad_files, only):
    """The gaps.json "failed" list: failed items, shape failures and misnamed files."""
    failed = [
        {"id": it["id"], "reason": it["check"]["detail"]}
        for it in ordered
        if it["check"]["status"] == "fail"
    ]
    failed += [{"id": f"{name}:line {k}", "reason": err} for name, k, err in shape_fail]
    failed += [
        {
            "id": name,
            "reason": "file name does not match SQ{n}_web.jsonl, SQ{n}_academic.jsonl or "
            "SQ{n}_data.jsonl",
        }
        for name in bad_files
    ]
    if only:  # shape failures of the other sub-questions stay from the earlier run
        prev = load_json(os.path.join(run_dir, "gaps.json"), {}).get("failed", [])
        listed = {f_["id"] for f_ in failed}
        failed += [
            f_
            for f_ in prev
            if not f_["id"].startswith("E")
            and not f_["id"].startswith(only + "_")
            and f_["id"] not in listed
        ]
    return failed


def summary_lines(sqs, ordered, failed):
    """The stdout summary of the merge: one line per sub-question, then the failures."""
    summary = []
    for sq in sqs:
        its = [it for it in ordered if it.get("sq") == sq]
        n = {
            s: sum(1 for it in its if it["check"]["status"] == s)
            for s in ("pass", "warn", "fail")
        }
        clusters = {it["cluster"] for it in its if it["check"]["status"] != "fail"}
        summary.append(
            f"{sq}: pass {n['pass']}, warn {n['warn']}, fail {n['fail']}, "
            f"independent clusters {len(clusters)}"
        )
    room = max(MAX_LINES - len(summary) - 1, 0)
    summary += [f"fail {f_['id']}: {f_['reason'][:160]}" for f_ in failed[:room]]
    if len(failed) > room:
        summary.append(f"... and {len(failed) - room} more failures (see gaps.json)")
    return summary


def merge(run_dir, only, offline):
    files, bad_files = collector_files(run_dir, only)
    if not files:
        print("error: no collect/SQ*_*.jsonl files to merge", file=sys.stderr)
        return 2
    dbs = {}
    ev_path = os.path.join(run_dir, "evidence.jsonl")
    old = (
        [it for _, it, _ in read_jsonl(ev_path) if it]
        if only and os.path.exists(ev_path)
        else []
    )
    next_id = max([int(it["id"][1:]) for it in old] + [0]) + 1

    items, shape_fail = collect_items(files, next_id)
    check_items(run_dir, items, offline, dbs)
    for it in items:
        if isinstance(it.get("url"), str):
            it["cluster"] = item_cluster(it)

    ordered = [it for it in old if it.get("sq") != only] + items
    unify_originators(ordered)
    with open(ev_path, "w", encoding="utf-8") as f:
        for it in ordered:
            f.write(json.dumps(it, ensure_ascii=False) + "\n")

    sqs = sub_question_ids(run_dir)
    for sq in sqs if only is None else [only]:
        write_digest(run_dir, sq, [it for it in ordered if it.get("sq") == sq])
    failed = failed_entries(run_dir, ordered, shape_fail, bad_files, only)
    empty = [
        sq
        for sq in sqs
        if not any(
            it.get("sq") == sq and it["check"]["status"] != "fail" for it in ordered
        )
    ]
    with open(os.path.join(run_dir, "gaps.json"), "w", encoding="utf-8") as f:
        json.dump(
            {"empty_sq": empty, "failed": failed}, f, ensure_ascii=False, indent=2
        )

    summary = summary_lines(sqs, ordered, failed)
    print("\n".join(summary[:MAX_LINES]))
    return 0


def main():
    _configure_stdout()
    ap = argparse.ArgumentParser(
        description="Lint collector files and merge them into evidence.jsonl."
    )
    ap.add_argument("--run-dir", required=True)
    ap.add_argument(
        "--lint", metavar="FILE", help="shape-check one collector file; no network"
    )
    ap.add_argument(
        "--only", metavar="SQn", help="re-run the merge for one sub-question"
    )
    ap.add_argument(
        "--append",
        metavar="FILE",
        help="check the items of FILE and add them after the highest evidence id",
    )
    ap.add_argument("--offline", action="store_true", help="no network (tests)")
    args = ap.parse_args()
    args.only = args.only.upper() if args.only else None
    if not os.path.isdir(args.run_dir):
        print(f"error: no such run directory: {args.run_dir}", file=sys.stderr)
        return 2
    try:
        if args.lint:
            return run_lint(args.run_dir, args.lint)
        if args.append:
            return append(args.run_dir, args.append, args.offline)
        return merge(args.run_dir, args.only, args.offline)
    except OSError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
