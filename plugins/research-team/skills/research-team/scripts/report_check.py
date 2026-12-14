#!/usr/bin/env python3
"""report_check.py - check report.md and write sources.md (research-team 2.1).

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
A sentence is a run of a paragraph up to its stop, a list item or a table row.
Then sources.md: the cited items, the uncited passing items, gaps.json, the leads the
collectors wrote to collect/leads_SQ*_*.jsonl and the search log.
Last, the counts for the final message: a "verified N: ..." line when verdicts.json exists and
a "screened N sentences: ..." line when screen.json exists.
--translation FILE compares FILE with report.md: marker sequence, multiset of numbers and the
count of lines starting with "#".

Exit codes: 0 = all checks pass / 1 = at least one failure / 2 = usage or I/O error
"""

import argparse
import collections
import glob
import json
import os
import re
import sys

REQUIRED_HEADINGS = ["## Answer", "## Findings", "## Disagreements and limits"]
MARKER = r"\[E\d+(?:\s*,\s*E\d+)*\]"
MARKER_RE = re.compile(MARKER)
TRAIL_RE = re.compile(r"(?:\s*" + MARKER + r")+")
# closing quotes and brackets after the stop belong to the sentence they close
END_RE = re.compile(r"[.?!。][\"'”’)\]]*(?=\s|$|\[E\d)")
TABLE_SEP_RE = re.compile(r"^\s*\|[\s:|-]+$")
BRACKET_RE = re.compile(r"\[\s*[Ee]\d[^\]]*\]")
ITEM_RE = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+")
ORDERED_RE = re.compile(r"^\s*(\d+)[.)]\s+")
NUMBER_RE = re.compile(r"[0-9][0-9,.]*")
ABBREVIATIONS = {
    "vs",
    "e.g",
    "i.e",
    "etc",
    "approx",
    "cf",
    "al",
    "inc",
    "ltd",
    "co",
    "no",
    "fig",
    "dr",
    "mr",
    "ms",
    "jan",
    "feb",
    "mar",
    "apr",
    "jun",
    "jul",
    "aug",
    "sep",
    "sept",
    "oct",
    "nov",
    "dec",
}
INITIALS_RE = re.compile(r"^(?:[A-Za-z]\.)*[A-Z]$")  # U.S, J


def _configure_stdout():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass


def is_abbreviation(text, i):
    """Does the period at text[i] close an abbreviation or an initial?"""
    if text[i] != ".":
        return False
    m = re.search(r"([A-Za-z][A-Za-z.]*)$", text[:i])
    word = m.group(1) if m else ""
    if word.lower() == "no":  # "No. 5" is a number sign; "said no." ends the sentence
        return bool(re.match(r"\s*\d", text[i + 1 :]))
    if word.lower() == "ms" and re.search(r"\d\s*ms$", text[:i]):  # "200 ms." is a unit
        return False
    return word.lower() in ABBREVIATIONS or bool(INITIALS_RE.match(word))


def split_sentences(text):
    """Split on . ? ! and the ideographic full stop before whitespace, end or a marker.

    Markers that follow the stop stay with the sentence they close.
    """
    out, pos = [], 0
    for m in END_RE.finditer(text):
        if m.start() < pos or is_abbreviation(text, m.start()):
            continue
        end = m.end()
        trail = TRAIL_RE.match(text, end)
        if trail:
            end = trail.end()
        out.append(text[pos:end].strip())
        pos = end
    if text[pos:].strip():
        out.append(text[pos:].strip())
    return out


def report_sentences(text):
    """Yield (h2 heading or None, sentence) for every sentence outside the headings.

    A paragraph is a run of plain lines, a list item or a table row is one unit, so each is a
    sentence boundary; a table's separator row, and its header row unless it carries a marker,
    are skipped.
    """
    section, buf, in_ordered = None, [], False

    def flush():
        if buf:
            unit = " ".join(s.strip() for s in buf)
            buf.clear()
            return [(section, s) for s in split_sentences(unit)]
        return []

    lines = text.splitlines()

    def is_row(k):
        return 0 <= k < len(lines) and lines[k].lstrip().startswith("|")

    def is_header(k):  # the first row of a table, when a separator row follows it
        return (
            is_row(k)
            and not is_row(k - 1)
            and k + 1 < len(lines)
            and bool(TABLE_SEP_RE.match(lines[k + 1]))
        )

    for k, line in enumerate(lines):
        ordered = ORDERED_RE.match(line)
        if line.startswith("#"):
            yield from flush()
            in_ordered = False
            if line.startswith("## "):
                section = line.strip()
        elif not line.strip():
            yield from flush()
            in_ordered = False
        elif line.lstrip().startswith("|"):
            yield from flush()
            in_ordered = False
            # a header row is checked only when it carries a marker
            skip = is_header(k - 1) or (is_header(k) and not MARKER_RE.search(line))
            if not skip:
                buf.append(line)
                yield from flush()
        # as in Markdown, a number other than 1 starts no list inside a paragraph, so a wrapped
        # line that begins "2025. " stays in its sentence
        elif ITEM_RE.match(line) and (
            not ordered or not buf or in_ordered or ordered.group(1) == "1"
        ):
            yield from flush()
            buf.append(ITEM_RE.sub("", line, count=1))
            in_ordered = bool(ordered)
        else:
            buf.append(line)
    yield from flush()


def marker_ids(text):
    return [i for m in MARKER_RE.findall(text) for i in re.findall(r"E\d+", m)]


def has_digit_outside_marker(sentence):
    # a digit glued to a preceding letter belongs to a name such as GPT-4 or H100
    return bool(
        re.search(r"(?<![A-Za-z\d])(?<![A-Za-z]-)\d", MARKER_RE.sub("", sentence))
    )


def numbers_of(text):
    """The numbers of a text outside markers: commas stripped, a trailing period removed."""
    return collections.Counter(
        n.replace(",", "").rstrip(".")
        for n in NUMBER_RE.findall(MARKER_RE.sub("", text))
    )


def squash(s):
    return re.sub(r"\s+", " ", s).strip()


def read_jsonl(path):
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def check_report(text, status_of, patch):
    failures = []
    lines = text.splitlines()
    for h in REQUIRED_HEADINGS:
        if h not in lines:
            failures.append(f"missing heading: {h}")
    for _, s in report_sentences(text):
        for i in marker_ids(s):
            if status_of.get(i) not in ("pass", "warn"):
                failures.append(f"dangling marker {i} in: {s[:100]}")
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
    a, b = marker_ids(report), marker_ids(translation)
    if a != b:
        failures.append(f"marker sequence differs: report {a} / translation {b}")
    na, nb = numbers_of(report), numbers_of(translation)
    if na != nb:
        only_a, only_b = sorted((na - nb).elements()), sorted((nb - na).elements())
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


def write_sources(run_dir, evidence, cited, gaps):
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
    out += [
        "",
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
    out += ["", "## Search log", ""]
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
        failures = check_report(report, status_of, patch)
        if glob.glob(
            os.path.join(args.run_dir, "claims", "batch_*.json")
        ) and not os.path.exists(vpath):
            failures.append(
                "verification incomplete: claims/batch_*.json exist but verdicts.json does not"
            )
        if translation is not None:
            failures += check_translation(report, translation)
        cited = set(marker_ids(report))
        write_sources(args.run_dir, evidence, cited, gaps)
    except (OSError, json.JSONDecodeError, KeyError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    for line in failures:
        print(line)
    print(
        f"{len(failures)} failures; {len(cited)} cited ids, {len(evidence)} evidence items; "
        "sources.md written"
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
