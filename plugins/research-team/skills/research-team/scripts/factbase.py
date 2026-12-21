"""factbase.py - write facts.md, the table of the figures a run collected.

Used by report_check.py. Each row is one passing or warn figure item that carries its reading.
The script copies every cell from evidence.jsonl, so no number in facts.md was retyped: the
value was matched verbatim against the cached source by check.py, and the metric, scope,
period, status and originator are the collector's reading of that source. The calc ledger
follows the table.
"""

import os
import re

from collector_item import has_figure_reading, is_figure


def cell(v):
    return str(v).replace("|", "/").replace("\n", " ").strip()


def sub_questions(run_dir):
    """{SQ id: text} from the brief's Sub-questions lines."""
    try:
        with open(os.path.join(run_dir, "brief.md"), encoding="utf-8") as f:
            brief = f.read()
    except OSError:
        return {}
    return {
        f"SQ{n}": " ".join(text.split())
        for n, text in re.findall(r"^\s*-\s*SQ(\d+):\s*(.+)$", brief, re.M)
    }


def write_facts(run_dir, evidence, cited, calcs):
    """Write facts.md. Returns the number of figure rows."""
    usable = [e for e in evidence if e["check"]["status"] != "fail" and is_figure(e)]
    rows = [e for e in usable if has_figure_reading(e)]
    bare = [e for e in usable if not has_figure_reading(e)]
    titles = sub_questions(run_dir)
    out = [
        "# Facts",
        "",
        "The figures this run collected, one row per evidence item. A script copied every cell "
        "from `evidence.jsonl`: the value stands as the source prints it and was matched "
        "against the cached page; the metric, scope, period, status and originator are the "
        "collector's reading of that source. Status is `actual` (counted or reported), "
        "`estimate` (modelled by the originator), `forecast` or `target`. Two rows compare "
        "only when their metric, scope and period agree. `cited` marks a row the report uses.",
        "",
    ]
    for sq in dict.fromkeys(e.get("sq") for e in rows):
        out += [f"## {sq}" + (f": {titles[sq]}" if sq in titles else ""), ""]
        out += [
            "| id | metric | value | scope | period | status | originator | source | grade | cited |",
            "|---|---|---|---|---|---|---|---|---|---|",
        ]
        for e in rows:
            if e.get("sq") != sq:
                continue
            source = f"{e['publisher']}, {e['date']}, {e['url']}"
            out.append(
                "| "
                + " | ".join(
                    cell(x)
                    for x in (
                        e["id"],
                        e["metric"],
                        e["value"],
                        e["scope"],
                        e["period"],
                        e["status"],
                        e["originator"],
                        source,
                        e["grade"]
                        + (" (warn)" if e["check"]["status"] == "warn" else ""),
                        "yes" if e["id"] in cited else "",
                    )
                )
                + " |"
            )
        out.append("")
    if not rows:
        out += ["No figure item with a reading passed the check.", ""]
    out += ["## Calculations", ""]
    out += [
        f"- {c['text']}" + (f" - {c['label']}" if c.get("label") else "")
        for c in calcs.values()
    ] or ["- none"]
    if bare:
        out += [
            "",
            "## Figures without a reading",
            "",
            "These items carry a number and no metric, scope, period, status or originator; "
            "read the source before using them.",
            "",
        ]
        out += [f"- {e['id']}: {cell(e['claim'])} ({e['url']})" for e in bare]
    with open(os.path.join(run_dir, "facts.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(out) + "\n")
    return len(rows)
