"""number_trace.py - trace every number of the report to the passages it cites.

Used by report_check.py. A number in a cited sentence must appear in the quote, the page
context, the abstract or the recorded reading of an item the sentence cites, or be the result
or an input of a calc it cites; a number in an uncited sentence of the report body must
appear in some source the report cites. Numbers compare by their significant digits, so a
change of unit or scale ("1兆2,000億円", "1.2 trillion yen") and a rounding ("26.47%",
"about 26%") still trace, while a number no cited source carries does not. Small bare
integers (12 or less) and digits inside a name (GPT-4, FY2025) are left to the screeners.
"""

import re

from collector_item import evidence_context, is_study
from figure_numbers import Pool, untraced
from sentence_split import calc_ids, evidence_ids_of, report_sentences

SECTIONS = (
    "## Answer",
    "## Findings",
    "## Terms",
    "## Beyond the question",
    "## Disagreements and limits",
)
AS_OF_RE = re.compile(r"As of (\d{4}-\d{2}(?:-\d{2})?)")
ITEM_FIELDS = ("quote", "title", "date", "value", "period", "scope", "metric")


def item_pool(run_dir, e):
    """The numbers a sentence may take from one evidence item."""
    pool = Pool()
    for key in ITEM_FIELDS:
        pool.add(e.get(key))
    pool.add(evidence_context(run_dir, e))
    if is_study(e):
        pool.add(e.get("basis"))
    return pool


def calc_pool(calc):
    pool = Pool()
    pool.add(calc.get("result_text"))
    for v in calc.get("values", []):
        pool.add(v)
    if calc.get("years"):
        pool.add(f"{calc['years']:g}")
    return pool


def trace(run_dir, report, evidence, calcs):
    """Return (failure lines, numbers checked). `evidence` and `calcs` are dicts by id."""
    base = Pool()
    for date in AS_OF_RE.findall(report[:600]):
        base.add(date)
    pools = {}

    def pool_of(i):
        if i not in pools:
            if i.startswith("K"):
                pools[i] = calc_pool(calcs[i]) if i in calcs else Pool()
            else:
                pools[i] = item_pool(run_dir, evidence[i]) if i in evidence else Pool()
        return pools[i]

    sentences = [(sec, s) for sec, s in report_sentences(report) if sec in SECTIONS]
    everything = Pool()
    everything.update(base)
    cited = []
    for _, s in sentences:
        ids = evidence_ids_of(s, calcs) + calc_ids(s)
        cited.append(ids)
        for i in ids:
            everything.update(pool_of(i))

    failures, checked = [], 0
    for (_, s), ids in zip(sentences, cited):
        if ids:
            pool = Pool()
            pool.update(base)
            for i in ids:
                pool.update(pool_of(i))
        else:
            pool = everything
        plain = re.sub(r"\[[EK]\d+(?:\s*,\s*[EK]\d+)*\]", "", s)
        missing = untraced(plain, pool)
        checked += 1
        if missing:
            where = "the passages it cites" if ids else "any source the report cites"
            failures.append(
                f"untraced number {', '.join(missing)} (absent from {where}) in: {s[:110]}"
            )
    return failures, checked
