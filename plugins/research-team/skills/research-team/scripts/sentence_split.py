"""sentence_split.py - split report.md into sentences and parse its evidence markers.

The splitter and the marker patterns that report_check.py and select_claims.py share. A
sentence is a run of a paragraph up to its stop, a list item or a table row; a marker is
[E3] or [E3, E5].
"""

import re

MARKER = r"\[E\d+(?:\s*,\s*E\d+)*\]"
MARKER_RE = re.compile(MARKER)
TRAIL_RE = re.compile(r"(?:\s*" + MARKER + r")+")
# closing quotes and brackets after the stop belong to the sentence they close
END_RE = re.compile(r"[.?!。][\"'”’)\]]*(?=\s|$|\[E\d)")
TABLE_SEP_RE = re.compile(r"^\s*\|[\s:|-]+$")
ITEM_RE = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+")
ORDERED_RE = re.compile(r"^\s*(\d+)[.)]\s+")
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
