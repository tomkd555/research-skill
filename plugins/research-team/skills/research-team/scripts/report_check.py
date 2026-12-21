#!/usr/bin/env python3
"""report_check.py - check report.md and write sources.md and facts.md (research-team 3.0).

Used in research-team Step 4 (before claims are selected), Step 6.3 (the machine check before
the report is delivered) and Step 7 (again after the translation is written). Standard library
only, no network. The sentence splitter and the marker parser defined here are shared with
select_claims.py.

Examples:
    python report_check.py --run-dir research/20261024-topic
    python report_check.py --run-dir research/20261024-topic --translation report.ja.md

Checks on report.md (one line per failure):
    1. the headings "## Answer", "## Findings", "## Disagreements and limits" exist
    2. every marker id exists in evidence.jsonl with status pass or warn
    3. no sentence in verdicts.json "patch" remains verbatim
    4. every bracket that starts like a marker parses as one
    5. verdicts.json exists when claims/batch_*.json exist ("verification incomplete")
    6. every calc marker [K1] names a line of calcs.jsonl whose inputs pass
    7. the number trace (number_trace.py): every number of a cited sentence appears in the
       passages or the calcs it cites, and every number of an uncited sentence in some source
       the report cites; a derived number goes through calc.py and is cited as [K1]
A sentence is a run of a paragraph up to its stop, a list item or a table row.
Then sources.md: the cited items, the uncited passing items, the calc ledger, gaps.json, the
leads the collectors wrote to collect/leads_SQ*_*.jsonl, the data APIs queried, the pages no
fetch could read, the frames' lists of what desk research does not reach, and the search log.
Then facts.md (factbase.py): the table of the figure items, each cell copied from
evidence.jsonl.
Last, the counts for the final message: a "verified N: ..." line when verdicts.json exists and
a "screened N sentences: ..." line when screen.json exists.
--translation FILE compares FILE with report.md: marker sequence, the multiset of the values
its numbers state (a number regrouped into the language's units, "JPY 462.0 billion" as
"4,620億円", is the same value; an integer of 12 or less found in the translation alone, a
month or a count English spells out, is accepted) and the count of lines starting with "#".

Exit codes: 0 = all checks pass / 1 = at least one failure / 2 = usage or I/O error
"""

import argparse
import collections
import glob
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import source_map  # noqa: E402
from calc import load_calcs  # noqa: E402
from factbase import write_facts  # noqa: E402
from figure_numbers import scaled_values  # noqa: E402
from number_trace import trace  # noqa: E402
from sentence_split import (  # noqa: E402,F401
    MARKER_RE,
    calc_ids,
    calc_inputs,
    evidence_ids_of,
    marker_ids,
    report_sentences,
)

REQUIRED_HEADINGS = ["## Answer", "## Findings", "## Disagreements and limits"]
BRACKET_RE = re.compile(r"\[\s*[EeKk]\d[^\]]*\]")


def _configure_stdout():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass


def has_digit_outside_marker(sentence):
    # a digit glued to a preceding letter belongs to a name such as GPT-4 or H100
    return bool(
        re.search(r"(?<![A-Za-z\d])(?<![A-Za-z]-)\d", MARKER_RE.sub("", sentence))
    )


SMALL_COUNTS = frozenset(str(n) for n in range(1, 13))


def numbers_of(text):
    """The numbers of a text outside markers, each as the value it states: "JPY 462.0
    billion" and "4,620億円" are one number, "462億円" is another. A translation may regroup
    a number into its language's units and may not change its value."""
    return collections.Counter(
        f"{value:.9g}" for _, value, _ in scaled_values(MARKER_RE.sub("", text))
    )


def squash(s):
    return re.sub(r"\s+", " ", s).strip()


def read_jsonl(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def check_report(text, status_of, patch, calcs=None):
    calcs = calcs or {}
    failures = []
    lines = text.splitlines()
    for h in REQUIRED_HEADINGS:
        if h not in lines:
            failures.append(f"missing heading: {h}")
    for _, s in report_sentences(text):
        for i in marker_ids(s):
            if status_of.get(i) not in ("pass", "warn"):
                failures.append(f"dangling marker {i} in: {s[:100]}")
        for k in calc_ids(s):
            if k not in calcs:
                failures.append(f"dangling calc marker {k} in: {s[:100]}")
                continue
            bad = [
                i
                for i in calc_inputs(k, calcs)
                if status_of.get(i) not in ("pass", "warn")
            ]
            if bad:
                failures.append(
                    f"calc {k} rests on {', '.join(bad)}, which did not pass, in: {s[:100]}"
                )
    for token in BRACKET_RE.findall(text):
        if not MARKER_RE.fullmatch(token):
            failures.append(f"malformed marker: {token}")
    flat = squash(text)
    for p in patch:
        if squash(p["sentence"]) in flat:
            failures.append(
                f"patched sentence {p['cid']} ({p['verdict']}) remains: "
                f"{p['sentence'][:100]}"
            )
    return failures


def check_translation(report, translation):
    failures = []
    a = marker_ids(report) + calc_ids(report)
    b = marker_ids(translation) + calc_ids(translation)
    if a != b:
        failures.append(f"marker sequence differs: report {a} / translation {b}")
    na, nb = numbers_of(report), numbers_of(translation)
    only_a = sorted((na - nb).elements())
    # a language writes with digits what English spells out: a month ("3月" for March), a
    # count ("2つ" for two). Such an integer of 12 or less on the translation side is no
    # changed figure; a figure the translation changed is still missing on the report side.
    only_b = sorted(n for n in (nb - na).elements() if n not in SMALL_COUNTS)
    if only_a or only_b:
        failures.append(
            f"numbers differ: only in report {only_a} / only in translation {only_b}"
        )
    ha = sum(1 for l in report.splitlines() if l.startswith("#"))
    hb = sum(1 for l in translation.splitlines() if l.startswith("#"))
    if ha != hb:
        failures.append(f"heading count differs: report {ha} / translation {hb}")
    return failures


def cell(v):
    return str(v).replace("|", "/").replace("\n", " ")


def json_objects(path):
    """The JSON objects of a collector's JSONL file; a line that is not a JSON object is skipped."""
    out = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(obj, dict):
                out.append(obj)
    return out


def lead_lines(run_dir):
    """One line per lead in collect/leads_SQ*_*.jsonl."""
    out = []
    for path in sorted(
        glob.glob(os.path.join(run_dir, "collect", "leads_SQ*_*.jsonl"))
    ):
        name = os.path.basename(path)[len("leads_") : -len(".jsonl")]
        for lead in json_objects(path):
            if lead.get("lead"):
                out.append(
                    f"- {name} ({cell(lead.get('kind', 'lead'))}): {cell(lead['lead'])}"
                    + (f" Why: {cell(lead['why'])}" if lead.get("why") else "")
                )
    return out


def write_sources(run_dir, evidence, cited, gaps, calcs=None, cited_calcs=()):
    by_id = {e["id"]: e for e in evidence}
    rows = [
        "| id | publisher | title | date | grade | url | check |",
        "|---|---|---|---|---|---|---|",
    ]
    for i in sorted(cited, key=lambda x: int(x[1:])):
        e = by_id.get(i)
        if e:
            rows.append(
                "| "
                + " | ".join(
                    cell(x)
                    for x in (
                        i,
                        e["publisher"],
                        e["title"],
                        e["date"],
                        e["grade"],
                        e["url"],
                        e["check"]["status"],
                    )
                )
                + " |"
            )
    uncited = [
        e for e in evidence if e["id"] not in cited and e["check"]["status"] != "fail"
    ]
    out = ["# Sources", "", "## Cited", "", *rows, "", "## Uncited passing items", ""]
    out += [
        f"- {e['id']}: {e['publisher']}, {e['title']}, {e['url']}" for e in uncited
    ] or ["- none"]
    out += ["", *source_map.calc_section(calcs or {}, cited_calcs)]
    out += [
        "## Gaps",
        "",
        "```json",
        json.dumps(gaps, ensure_ascii=False, indent=2),
        "```",
        "",
        "## Leads",
        "",
        "Related questions the collectors surfaced. The follow-up sub-questions in `brief.md` "
        "say which were pursued.",
        "",
    ]
    out += lead_lines(run_dir) or ["- none"]
    out += [
        "",
        *source_map.data_section(run_dir),
        *source_map.unreached_section(run_dir),
        *source_map.beyond_section(run_dir),
    ]
    out += ["## Search log", ""]
    for path in sorted(
        glob.glob(os.path.join(run_dir, "collect", "searches_SQ*_*.jsonl"))
    ):
        name = os.path.basename(path)[len("searches_") : -len(".jsonl")]
        out += [
            f"### {name}",
            "",
            "| query | purpose | results | new sources |",
            "|---|---|---|---|",
        ]
        out += [
            "| "
            + " | ".join(
                cell(r.get(k, ""))
                for k in ("query", "purpose", "results", "new_sources")
            )
            + " |"
            for r in json_objects(path)
        ]
        out.append("")
    with open(os.path.join(run_dir, "sources.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(out))


def main():
    _configure_stdout()
    ap = argparse.ArgumentParser(description="Check report.md and write sources.md.")
    ap.add_argument("--run-dir", required=True)
    ap.add_argument("--translation", metavar="FILE", help="compare FILE with report.md")
    args = ap.parse_args()
    try:
        with open(os.path.join(args.run_dir, "report.md"), encoding="utf-8") as f:
            report = f.read()
        evidence = read_jsonl(os.path.join(args.run_dir, "evidence.jsonl"))
        gaps = {"empty_sq": [], "failed": []}
        if os.path.exists(os.path.join(args.run_dir, "gaps.json")):
            with open(os.path.join(args.run_dir, "gaps.json"), encoding="utf-8") as f:
                gaps = json.load(f)
        patch = []
        vpath = os.path.join(args.run_dir, "verdicts.json")
        if os.path.exists(vpath):
            with open(vpath, encoding="utf-8") as f:
                patch = json.load(f).get("patch", [])
        translation = None
        if args.translation:
            tpath = (
                args.translation
                if os.path.isabs(args.translation)
                else os.path.join(args.run_dir, args.translation)
            )
            with open(tpath, encoding="utf-8") as f:
                translation = f.read()
        status_of = {e["id"]: e["check"]["status"] for e in evidence}
        calcs = load_calcs(args.run_dir)
        failures = check_report(report, status_of, patch, calcs)
        traced, sentences = trace(
            args.run_dir, report, {e["id"]: e for e in evidence}, calcs
        )
        failures += traced
        if glob.glob(
            os.path.join(args.run_dir, "claims", "batch_*.json")
        ) and not os.path.exists(vpath):
            failures.append(
                "verification incomplete: claims/batch_*.json exist but verdicts.json does not"
            )
        if translation is not None:
            failures += check_translation(report, translation)
        cited = set(evidence_ids_of(report, calcs))
        cited_calcs = set(calc_ids(report))
        write_sources(args.run_dir, evidence, cited, gaps, calcs, cited_calcs)
        figures = write_facts(args.run_dir, evidence, cited, calcs)
    except (OSError, json.JSONDecodeError, KeyError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    for line in failures:
        print(line)
    print(
        f"{len(failures)} failures; {len(cited)} cited ids, {len(evidence)} evidence items; "
        f"number trace over {sentences} sentences, {len(traced)} with an untraced number; "
        f"sources.md written; facts.md written with {figures} figures"
    )
    try:
        for line in count_lines(args.run_dir):
            print(line)
    except (OSError, json.JSONDecodeError, AttributeError, TypeError) as exc:
        print(f"error: counts unreadable: {exc}", file=sys.stderr)
        return 2
    return 1 if failures else 0


def count_lines(run_dir):
    """The verification and screen counts that step 8's final message reports."""
    lines = []
    vpath = os.path.join(run_dir, "verdicts.json")
    if os.path.exists(vpath):
        with open(vpath, encoding="utf-8") as f:
            v = json.load(f)
        n = collections.Counter(x.get("verdict") for x in v.get("verdicts", []))
        lines.append(
            f"verified {len(v.get('verdicts', []))}: supported {n['supported']}, "
            f"partial {n['partial']}, unsupported {n['unsupported']}, "
            f"contradicted {n['contradicted']}; patched {len(v.get('patch', []))}"
        )
    spath = os.path.join(run_dir, "screen.json")
    if os.path.exists(spath):
        with open(spath, encoding="utf-8") as f:
            c = json.load(f).get("counts", {})
        lines.append(
            f"screened {sum(c.values())} sentences: {c.get('drift', 0)} drift, "
            f"{c.get('uncited_fact', 0)} uncited facts, "
            f"{c.get('own_cited', 0)} readings under a source marker"
        )
    return lines


if __name__ == "__main__":
    sys.exit(main())
