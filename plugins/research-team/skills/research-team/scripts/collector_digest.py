"""collector_digest.py - the digests/SQ{n}.md files that check.py writes for the writer.

Each passing or warn item is printed with its quote inside a stretch of the
cached page, the study line of a study item, the figure line of a figure item, and the
abstract of a paper once per paper.
"""

import os

from collector_item import context_of, figure_line, page_text, study_line
from collector_lint import paper_record


def write_digest(run_dir, sq, items):
    lines, dbs, abstract_at = [], {}, {}
    for it in items:
        if it["check"]["status"] == "fail":
            continue
        text = None if it.get("paper") else page_text(run_dir, it["url"])
        lines += [
            f"### {it['id']} ({it['grade']}, {it['stance']}, {it['kind']}) "
            f"{it['check']['status']}, cluster {it['cluster']}",
            "",
            it["claim"],
            "",
            f"{it['publisher']}, {it['date']}, {it['url']}",
            "",
        ]
        if study_line(it):
            lines += [study_line(it), ""]
        if figure_line(it):
            lines += [figure_line(it), ""]
        lines += ["> " + (context_of(text, it["quote"]) if text else it["quote"]), ""]
        if it.get(
            "paper"
        ):  # the writer reads the quote inside its abstract, once per paper
            rec, _ = paper_record(run_dir, it, dbs)
            abstract = " ".join(((rec or {}).get("abstract") or "").split())
            if abstract and it["paper"] in abstract_at:
                lines += [f"Abstract: under {abstract_at[it['paper']]}", ""]
            elif abstract:
                abstract_at[it["paper"]] = it["id"]
                lines += ["Abstract: " + abstract, ""]
    os.makedirs(os.path.join(run_dir, "digests"), exist_ok=True)
    with open(os.path.join(run_dir, "digests", f"{sq}.md"), "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
