#!/usr/bin/env python3
"""select_claims.py - pick the cited sentences of report.md for independent verification.

Used in research-team Step 5.3, before the verifiers start. Standard library only, no network.

Example:
    python select_claims.py --run-dir research/20261024-topic --cap 10

Candidates are the sentences (a list item or a table row is one sentence) of report.md that
carry a marker; a calc marker [K1] stands for the evidence items the calc rests on, and the
claim carries the calc's ledger line under "calc". Evidence ids missing from evidence.jsonl or
with check status fail are dropped;
a sentence left with no evidence is skipped and printed. Order: the sentences that match a
"priority" sentence of screen.json (when it exists; markers removed, difflib ratio 0.8 or
more), then sentences under "## Answer", then sentences that cite a study item (paper, doi or
arxiv_id set), then sentences with a digit, then the rest, each group in report order. The
list is cut at --cap and written as claims/batch_{k}.json, 5 claims per file, each claim with
its evidence quotes, urls and page paths ("page" is a cached page, or abstracts/{id}.txt for
a paper item whose abstract is in collect/papers_{sq}.json, else null) and its context (the
paper's abstract, else the quote with up to 400 characters of the cached page around it, else
the quote; screen_claims.py builds its batches the same way). A paper item whose db record has
an open-access copy also carries "fulltext", its URL; a figure item carries "figure", the
line on its value, metric, scope, period, status and originator. Removes the batches and
verdicts of an earlier run, verdicts.json included. Prints the batch paths and the number of
candidates the cap dropped.

Exit codes: 0 = batches written / 2 = usage or I/O error
"""

import argparse
import difflib
import glob
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import citation_verifier as cv  # noqa: E402
import report_check as rc  # noqa: E402
from collector_item import (  # noqa: E402
    evidence_context,
    figure_line,
    is_study,
    paper_abstract,
    paper_db_record,
)
from sentence_split import MARKER  # noqa: E402

BATCH_SIZE = 5
SIMILAR = (
    0.8  # difflib ratio at which a report sentence counts as a screen priority sentence
)


def plain(sentence):
    """The sentence with each marker and the whitespace before it removed, spaces collapsed."""
    return re.sub(r"\s+", " ", re.sub(r"\s*" + MARKER, "", sentence)).strip()


def screen_priority(run_dir):
    """The priority sentences of screen.json in plain form, or [] when there is no screen."""
    try:
        with open(os.path.join(run_dir, "screen.json"), encoding="utf-8") as f:
            return [plain(s) for s in json.load(f).get("priority", [])]
    except OSError:
        return []


def flagged(sentence, priority):
    # a writer may reword a flagged sentence while citing it, so the match is by similarity
    p = plain(sentence)
    return any(difflib.SequenceMatcher(None, p, q).ratio() >= SIMILAR for q in priority)


def cited_sentences(report, evidence, calcs=None):
    """The report sentences that carry a marker of a usable item, and those that do not."""
    cited, skipped = [], []
    for sec, s in rc.report_sentences(report):
        ids = rc.evidence_ids_of(s, calcs or {})
        if not ids:
            continue
        # a missing or failed item is a dangling marker that report_check rejects later
        if any(
            i in evidence and (evidence[i].get("check") or {}).get("status") != "fail"
            for i in ids
        ):
            cited.append((sec, s))
        else:
            skipped.append(s)
    return cited, skipped


def order_candidates(cited, evidence, priority):
    """Order the cited sentences for verification. Returns (screen priority sentences, all)."""
    first = [s for _, s in cited if flagged(s, priority)]
    cited = [(sec, s) for sec, s in cited if s not in first]
    answer = [s for sec, s in cited if sec == "## Answer"]
    rest = [s for sec, s in cited if sec != "## Answer"]
    # a sentence on a study is where a reading goes wrong, so it is verified before a bare figure
    study = [
        s for s in rest if any(is_study(evidence.get(i, {})) for i in rc.marker_ids(s))
    ]
    # a derived number is checked before a number the source prints
    study += [s for s in rest if s not in study and rc.calc_ids(s)]
    rest = [s for s in rest if s not in study]
    ordered = (
        first
        + answer
        + study
        + [s for s in rest if rc.has_digit_outside_marker(s)]
        + [s for s in rest if not rc.has_digit_outside_marker(s)]
    )
    return first, ordered


def claim_calcs(sentence, calcs):
    """The ledger lines of the calcs a sentence cites, each with the label that says what the
    result is and in what unit."""
    return [
        calcs[k]["text"]
        + (f"; label: {calcs[k]['label']}" if calcs[k].get("label") else "")
        for k in rc.calc_ids(sentence)
        if k in calcs
    ]


def claim_evidence(run_dir, sentence, evidence, calcs=None):
    """The evidence entries of one claim: quote, url, page path and context per usable item."""
    ev = []
    for i in rc.evidence_ids_of(sentence, calcs or {}):
        e = evidence.get(i)
        if e is None or (e.get("check") or {}).get("status") == "fail":
            continue
        # the cache file name derives from the url; index.json can lose entries
        name = cv.cache_name(e["url"])
        cached = os.path.exists(os.path.join(run_dir, "pages", name))
        page = None if e.get("paper") or not cached else "pages/" + name
        abstract = paper_abstract(run_dir, e)
        if abstract:
            page = f"abstracts/{i}.txt"
            os.makedirs(os.path.join(run_dir, "abstracts"), exist_ok=True)
            with open(os.path.join(run_dir, page), "w", encoding="utf-8") as f:
                f.write(abstract)
        ev.append(
            {
                "id": i,
                "quote": e["quote"],
                "url": e["url"],
                "page": page,
                "context": evidence_context(run_dir, e),
            }
        )
        fulltext = (paper_db_record(run_dir, e) or {}).get("oa_url")
        if fulltext:
            ev[-1]["fulltext"] = fulltext
        if figure_line(e):
            ev[-1]["figure"] = figure_line(e)[len("Figure: ") :]
    return ev


def build_claim(run_dir, n, sentence, evidence, calcs):
    claim = {
        "cid": f"C{n}",
        "sentence": sentence,
        "evidence": claim_evidence(run_dir, sentence, evidence, calcs),
    }
    if claim_calcs(sentence, calcs):
        claim["calc"] = claim_calcs(sentence, calcs)
    return claim


def write_batches(run_dir, claims):
    """Write claims/batch_{k}.json, removing the batches and verdicts of an earlier run."""
    os.makedirs(os.path.join(run_dir, "claims"), exist_ok=True)
    # a rerun must not leave batches or verdicts of an earlier report behind
    old_files = [os.path.join(run_dir, "verdicts.json")]
    for pattern in ("batch_*.json", "verdicts_*.json"):
        old_files += glob.glob(os.path.join(run_dir, "claims", pattern))
    for old in old_files:
        if os.path.exists(old):
            os.remove(old)
    paths = []
    for k in range(0, len(claims), BATCH_SIZE):
        path = os.path.join(run_dir, "claims", f"batch_{k // BATCH_SIZE + 1}.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(claims[k : k + BATCH_SIZE], f, ensure_ascii=False, indent=2)
        paths.append(path)
    return paths


def main():
    rc._configure_stdout()
    ap = argparse.ArgumentParser(
        description="Select cited report sentences for verification."
    )
    ap.add_argument("--run-dir", required=True)
    ap.add_argument(
        "--cap",
        type=int,
        required=True,
        help="most claims to verify (10 STANDARD, 25 DEEP)",
    )
    args = ap.parse_args()
    try:
        with open(os.path.join(args.run_dir, "report.md"), encoding="utf-8") as f:
            report = f.read()
        evidence = {
            e["id"]: e
            for e in rc.read_jsonl(os.path.join(args.run_dir, "evidence.jsonl"))
        }

        calcs = rc.load_calcs(args.run_dir)
        cited, skipped = cited_sentences(report, evidence, calcs)
        priority = screen_priority(args.run_dir)
        first, ordered = order_candidates(cited, evidence, priority)
        chosen = ordered[: max(args.cap, 0)]

        claims = [
            build_claim(args.run_dir, n, s, evidence, calcs)
            for n, s in enumerate(chosen, 1)
        ]
        paths = write_batches(args.run_dir, claims)
    except (OSError, json.JSONDecodeError, KeyError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print("\n".join(paths))
    for s in skipped:
        print(f"skipped (no usable evidence): {s}")
    print(
        f"{len(claims)} claims in {len(paths)} batches; {len(ordered) - len(chosen)} candidates "
        "dropped by the cap"
    )
    if priority:
        print(
            f"{sum(1 for s in chosen if s in first)} of {len(first)} screen priority "
            "sentences within the cap"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
