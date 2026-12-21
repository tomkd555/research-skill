#!/usr/bin/env python3
"""screen_claims.py - compare every report sentence with its cited quotes (research-team 3.0).

Used in research-team Step 5.1 (--write, before the screeners start) and Step 5.2 (--apply,
after every screener has written screen/labels_{k}.json). Standard library only, no network.

Examples:
    python screen_claims.py --run-dir research/20261024-topic --write
    python screen_claims.py --run-dir research/20261024-topic --apply

--write: every sentence of report.md under "## Answer", "## Findings", "## Terms", "## Beyond
the question" and "## Disagreements and limits" becomes {"sid", "section", "sentence", "evidence":
[{"id", "claim", "quote", "context"}]} in screen/batch_{k}.json, at most 40 sentences per file
and fewer where the quoted passages are long, so a screener reads its file in one call.
"context" is the quote with up to 400 characters of the cached page around it, the abstract
of a paper item, or the quote alone. A study item also carries "study", the digest's line on
its design, basis and the role of the quoted passage; a figure item carries "figure", the
line on its value, metric, scope, period, status and originator; a sentence that cites a
calc carries "calc", the ledger lines. Earlier screen/ files and screen.json are removed first.
--apply: reads screen/batch_*.json and screen/labels_*.json ({"sid", "label", "reason"}, label
one of ok, drift, uncited_fact, own, own_cited) and writes screen.json {"counts", "priority",
"fix"}. "priority" holds the drift, uncited_fact and own_cited sentences, which
select_claims.py puts first; "fix" holds the uncited_fact and own_cited ones with their
reasons, printed one per line.

Exit codes: 0 = written / 1 = a sid without a label, an unknown sid, a repeated sid or an
unknown label (nothing written) / 2 = usage or I/O error
"""

import argparse
import collections
import glob
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import report_check as rc  # noqa: E402
import select_claims as sc  # noqa: E402
from collector_item import figure_line, study_line  # noqa: E402

SECTIONS = (
    "## Answer",
    "## Findings",
    "## Terms",
    "## Beyond the question",
    "## Disagreements and limits",
)
LABELS = ("ok", "drift", "uncited_fact", "own", "own_cited")
PRIORITY = ("drift", "uncited_fact", "own_cited")
FIX = ("uncited_fact", "own_cited")
BATCH_SIZE = 40
BATCH_TOKENS = 18000  # one Read call returns about 25,000 tokens


def evidence_of(run_dir, sentence, evidence, calcs=None):
    out = []
    for i in rc.evidence_ids_of(sentence, calcs or {}):
        e = evidence.get(i)
        if e is None:
            continue
        out.append(
            {
                "id": i,
                "claim": e.get("claim", ""),
                "quote": e["quote"],
                "context": sc.evidence_context(run_dir, e),
            }
        )
        if study_line(e):
            out[-1]["study"] = study_line(e)[len("Study: ") :]
        if figure_line(e):
            out[-1]["figure"] = figure_line(e)[len("Figure: ") :]
    return out


def reading_cost(row):
    """A rough token count of a row: non-ASCII text (Japanese quotes) costs about a token a
    character, ASCII text about a quarter of one."""
    text = json.dumps(row, ensure_ascii=False)
    wide = sum(1 for ch in text if ord(ch) > 127)
    return wide * 1.2 + (len(text) - wide) * 0.3


def batches(rows):
    """Split the rows into files a screener reads in one call: at most BATCH_SIZE sentences
    and about BATCH_TOKENS tokens each."""
    out, cost = [[]], 0
    for row in rows:
        c = reading_cost(row)
        if out[-1] and (len(out[-1]) == BATCH_SIZE or cost + c > BATCH_TOKENS):
            out.append([])
            cost = 0
        out[-1].append(row)
        cost += c
    return [b for b in out if b]


def write(run_dir):
    with open(os.path.join(run_dir, "report.md"), encoding="utf-8") as f:
        report = f.read()
    evidence = {
        e["id"]: e for e in rc.read_jsonl(os.path.join(run_dir, "evidence.jsonl"))
    }
    picked = [(sec, s) for sec, s in rc.report_sentences(report) if sec in SECTIONS]
    calcs = rc.load_calcs(run_dir)
    rows = [
        {
            "sid": f"S{n}",
            "section": sec[3:],
            "sentence": s,
            "evidence": evidence_of(run_dir, s, evidence, calcs),
        }
        for n, (sec, s) in enumerate(picked, 1)
    ]
    for row in rows:
        if sc.claim_calcs(row["sentence"], calcs):
            row["calc"] = sc.claim_calcs(row["sentence"], calcs)
    screen_dir = os.path.join(run_dir, "screen")
    os.makedirs(screen_dir, exist_ok=True)
    # a rerun must not leave the batches, labels or result of an earlier report behind
    for old in glob.glob(os.path.join(screen_dir, "*.json")) + [
        os.path.join(run_dir, "screen.json")
    ]:
        if os.path.exists(old):
            os.remove(old)
    paths = []
    for k, batch in enumerate(batches(rows), 1):
        path = os.path.join(screen_dir, f"batch_{k}.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(batch, f, ensure_ascii=False, indent=2)
        paths.append(path)
    print("\n".join(paths))
    print(f"{len(rows)} sentences in {len(paths)} batches")
    return 0


def load_all(pattern):
    rows = []
    for path in sorted(glob.glob(pattern)):
        with open(path, encoding="utf-8") as f:
            try:
                data = json.load(f)
            except json.JSONDecodeError as exc:
                raise ValueError(f"{path}: {exc}") from exc
        if not isinstance(data, list):
            raise ValueError(f"{path}: expected a JSON list")
        rows += data
    return rows


def apply(run_dir):
    screen_dir = os.path.join(run_dir, "screen")
    batches = load_all(os.path.join(screen_dir, "batch_*.json"))
    labels = load_all(os.path.join(screen_dir, "labels_*.json"))
    by_sid = {s["sid"]: s for s in batches}
    errors, seen = [], {}
    for n, lab in enumerate(labels, 1):
        sid = lab.get("sid") if isinstance(lab, dict) else None
        if not isinstance(lab, dict):
            errors.append(f"label entry {n} is not a JSON object")
        elif sid not in by_sid:
            errors.append(f"label for unknown sid {sid!r}")
        elif sid in seen:
            errors.append(f"{sid}: more than one label")
        elif lab.get("label") not in LABELS:
            errors.append(f"{sid}: unknown label {lab.get('label')!r}")
        else:
            seen[sid] = lab
    named = {lab.get("sid") for lab in labels if isinstance(lab, dict)}
    errors += [f"{sid}: no label" for sid in by_sid if sid not in named]
    if errors:
        print("\n".join(errors))
        return 1

    counts = collections.Counter(seen[sid]["label"] for sid in by_sid)
    priority = [
        by_sid[sid]["sentence"] for sid in by_sid if seen[sid]["label"] in PRIORITY
    ]
    fix = [
        {
            "sid": sid,
            "label": seen[sid]["label"],
            "sentence": by_sid[sid]["sentence"],
            "reason": seen[sid].get("reason", ""),
        }
        for sid in by_sid
        if seen[sid]["label"] in FIX
    ]
    with open(os.path.join(run_dir, "screen.json"), "w", encoding="utf-8") as f:
        json.dump(
            {
                "counts": {k: counts[k] for k in LABELS},
                "priority": priority,
                "fix": fix,
            },
            f,
            ensure_ascii=False,
            indent=2,
        )
    print(
        f"screened {len(by_sid)} sentences: {counts['drift']} drift, {counts['uncited_fact']} "
        f"uncited facts, {counts['own_cited']} readings under a source marker"
    )
    for x in fix:
        print(f"{x['sid']} {x['label']}: {x['reason']} | {x['sentence']}")
    return 0


def main():
    rc._configure_stdout()
    ap = argparse.ArgumentParser(
        description="Compare every report sentence with its cited quotes."
    )
    ap.add_argument("--run-dir", required=True)
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--write", action="store_true", help="write screen/batch_{k}.json"
    )
    mode.add_argument(
        "--apply", action="store_true", help="merge the labels into screen.json"
    )
    args = ap.parse_args()
    try:
        return write(args.run_dir) if args.write else apply(args.run_dir)
    except (OSError, ValueError, KeyError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
