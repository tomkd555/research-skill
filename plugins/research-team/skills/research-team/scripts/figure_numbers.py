"""figure_numbers.py - read the numbers of a text for the number trace and the calc ledger.

Two readings, no network:

- number_tokens(text): every number of a sentence or a source passage as a token with a
  magnitude-free key (its significant digits), so "1.2 trillion yen", "1兆2,000億円" and
  "1,200 billion" compare equal, and "about 26%" traces to "26.47%". report_check.py uses it
  to trace each number of a report sentence to the passages the sentence cites.
- parse_value(text): the one number of an evidence item's `value` with its scale applied
  ("1兆2,000億円" is 1.2e12, "3.4 billion" is 3.4e9), for calc.py.

A digit glued to a preceding letter belongs to a name (GPT-4, FY2025, H100) and is no token.
"""

import re
import unicodedata

NUM = r"\d+(?:,\d+)*(?:\.\d+)?"
# a number that starts a token: no letter or digit before it, and no "letter-" before it
START = r"(?<![A-Za-z\d.])(?<![A-Za-z]-)"
DATE_RE = re.compile(START + r"(\d{4})-(\d{2})(?:-(\d{2}))?(?![\d])")
JA_SMALL = {"十": 10, "百": 100, "千": 1000}
JA_BIG = {"万": 10**4, "億": 10**8, "兆": 10**12}
JA_GROUP = r"(" + NUM + r")\s*([十百千]?)([万億兆]?)"
JA_COMPOUND_RE = re.compile(
    START + r"(?:" + NUM + r"\s*(?:[十百千][万億兆]?|[万億兆]))+"
)
WARI_RE = re.compile(START + r"(\d+)割(?:(\d)分)?")
NUM_RE = re.compile(START + r"(" + NUM + r")")
ORDINAL_RE = re.compile(r"(?:st|nd|rd|th)\b")
ERA_RE = re.compile(r"(令和|平成|昭和)\s*(元|\d+)\s*年")
ERA_BASE = {"令和": 2018, "平成": 1988, "昭和": 1925}
EN_SCALE = {
    "thousand": 1e3,
    "million": 1e6,
    "billion": 1e9,
    "trillion": 1e12,
}
EN_SUFFIX = {"k": 1e3, "m": 1e6, "mn": 1e6, "bn": 1e9, "b": 1e9, "tn": 1e12}
EN_SCALE_RE = re.compile(r"\s*(thousand|million|billion|trillion)\b", re.I)
EN_SUFFIX_RE = re.compile(r"(k|mn|m|bn|b|tn)\b", re.I)
CURRENCY = "$¥€£₩₹"
# what turns a small integer into a quantity worth tracing
QUANTITY_AFTER_RE = re.compile(
    r"\s*(%|percent|per cent|x\b|×|times\b|-fold|倍|pp\b|bp\b|bps\b|"
    r"thousand|million|billion|trillion)",
    re.I,
)
SMALL_MAX = 12


def nfkc(text):
    return unicodedata.normalize("NFKC", text or "")


def digits_key(number):
    """The significant digits of a number string: "1,200.50" and "0.0012005" both give "12005"."""
    d = re.sub(r"\D", "", number).lstrip("0").rstrip("0")
    return d or "0"


def value_key(value):
    """The significant digits of a float, for a compound such as 1兆2,000億."""
    return digits_key(f"{value:.6f}")


def ja_compound_value(text):
    """The value of a run such as "1兆2,000億", "3億5千万" or "1,234百万"."""
    total = 0.0
    for num, small, big in re.findall(JA_GROUP, text):
        if not (small or big):
            continue
        total += (
            float(num.replace(",", "")) * JA_SMALL.get(small, 1) * JA_BIG.get(big, 1)
        )
    return total


def _is_year(number):
    return bool(re.fullmatch(r"(19|20)\d\d", number))


def _blank(text, start, end):
    return text[:start] + " " * (end - start) + text[end:]


def number_tokens(text):
    """The numbers of a text as [{"text", "key", "kind"}], kind one of year, small, num.

    An ISO date gives its year alone. A small integer (12 or less, bare) is kind small unless
    a percent sign, a multiplier or a scale word follows it or a currency sign precedes it.
    """
    text = nfkc(text)
    tokens = []
    for m in DATE_RE.finditer(text):
        tokens.append({"text": m.group(0), "key": m.group(1), "kind": "year"})
    text = DATE_RE.sub(lambda m: " " * len(m.group(0)), text)
    for m in WARI_RE.finditer(text):
        tokens.append(
            {
                "text": m.group(0),
                "key": digits_key(m.group(1) + (m.group(2) or "")),
                "kind": "num",
            }
        )
    text = WARI_RE.sub(lambda m: " " * len(m.group(0)), text)
    for m in list(JA_COMPOUND_RE.finditer(text)):
        tokens.append(
            {
                "text": m.group(0),
                "key": value_key(ja_compound_value(m.group(0))),
                "kind": "num",
            }
        )
        # the parts of a compound are numbers the source printed, so they stay in the pool
        for part in re.findall(NUM, m.group(0)):
            tokens.append({"text": part, "key": digits_key(part), "kind": "part"})
        text = _blank(text, m.start(), m.end())
    for m in NUM_RE.finditer(text):
        number, after = m.group(1), text[m.end() :]
        if ORDINAL_RE.match(after):
            continue
        before = text[: m.start()].rstrip()[-1:]
        bare = number.replace(",", "")
        if _is_year(number):
            kind = "year"
        elif (
            re.fullmatch(r"\d+", number)
            and int(bare) <= SMALL_MAX
            and not QUANTITY_AFTER_RE.match(after)
            and not (before and before in CURRENCY)
        ):
            kind = "small"
        else:
            kind = "num"
        tokens.append(
            {
                "text": number,
                "key": bare if kind == "year" else digits_key(number),
                "kind": kind,
            }
        )
    return tokens


def era_years(text):
    """The Gregorian years of the Japanese era years in a text: 令和7年 gives 2025."""
    out = set()
    for era, n in ERA_RE.findall(nfkc(text)):
        out.add(str(ERA_BASE[era] + (1 if n == "元" else int(n))))
    return out


KANJI_DIGIT = {c: i for i, c in enumerate("〇一二三四五六七八九")}
KANJI_RUN_RE = re.compile(
    r"[〇一二三四五六七八九十百千万億兆]+(?=[年月日円人社件条項号倍歳名個回期割分%])"
)


def kanji_value(run):
    """The value of a number written in kanji: "三十一" is 31, "千万" is 10,000,000, "二〇二七"
    is 2027. None for a run that holds no number (a lone 万, 億 or 兆)."""
    if not any(c in KANJI_DIGIT or c in JA_SMALL for c in run):
        return None
    if len(run) > 1 and all(c in KANJI_DIGIT for c in run):
        return int("".join(str(KANJI_DIGIT[c]) for c in run))
    total = section = num = 0
    for c in run:
        if c in KANJI_DIGIT:
            num = num * 10 + KANJI_DIGIT[c]
        elif c in JA_SMALL:
            section += (num or 1) * JA_SMALL[c]
            num = 0
        else:
            total += (section + num or 1) * JA_BIG[c]
            section = num = 0
    return total + section + num


def kanji_numbers(text):
    """Rewrite the kanji numbers that stand before a counter or a unit in Arabic digits, as
    the text of a Japanese law writes them: "令和九年三月三十一日" becomes "令和9年3月31日",
    "一兆円以上" becomes "1000000000000円以上"."""

    def digits(m):
        value = kanji_value(m.group(0))
        return m.group(0) if value is None else str(value)

    return KANJI_RUN_RE.sub(digits, text)


class Pool:
    """The numbers of the passages a sentence cites."""

    def __init__(self):
        self.keys = set()
        self.years = set()

    def add(self, text):
        if not text:
            return
        text = kanji_numbers(str(text))
        for t in number_tokens(text):
            if t["kind"] == "year":
                self.years.add(t["key"])
            elif t["kind"] != "small":
                # a bare small integer (a month, a list number) vouches for no quantity
                self.keys.add(t["key"])
        self.years |= era_years(text)

    def update(self, other):
        self.keys |= other.keys
        self.years |= other.years

    def has(self, token):
        """A year matches a year of the pool; any other number matches a pool number it
        equals, truncates or rounds (the magnitude is not compared)."""
        if token["kind"] == "year":
            return token["key"] in self.years
        return any(key_matches(token["key"], p) for p in self.keys)


def key_matches(s, p):
    """Does the sentence's number s restate the source's number p, exactly, truncated or rounded?"""
    if s == p or p.startswith(s):
        return True
    if len(s) < len(p):
        head = int(p[: len(s)]) + (1 if p[len(s)] >= "5" else 0)
        return (str(head).rstrip("0") or "0") == s
    return False


def untraced(sentence, pool):
    """The number texts of a sentence that the pool does not carry."""
    return [
        t["text"]
        for t in number_tokens(sentence)
        if t["kind"] in ("num", "year") and not pool.has(t)
    ]


def scaled_values(text):
    """Every number of a text as (start, value, is_percent), each read with its scale:
    "1兆2,000億" is 1.2e12, "3.4 billion" is 3.4e9, "3割" is 30 percent."""
    text = nfkc(text)
    found = []
    work = text
    for m in list(JA_COMPOUND_RE.finditer(work)):
        found.append((m.start(), ja_compound_value(m.group(0)), False))
        work = _blank(work, m.start(), m.end())
    for m in list(WARI_RE.finditer(work)):
        found.append((m.start(), float(m.group(1)) * 10 + float(m.group(2) or 0), True))
        work = _blank(work, m.start(), m.end())
    for m in NUM_RE.finditer(work):
        value = float(m.group(1).replace(",", ""))
        after = work[m.end() :]
        scale = EN_SCALE_RE.match(after)
        suffix = EN_SUFFIX_RE.match(after)
        before = work[: m.start()].rstrip()[-1:]
        if scale:
            value *= EN_SCALE[scale.group(1).lower()]
            after = after[scale.end() :]
        elif suffix and before and before in CURRENCY:
            value *= EN_SUFFIX[suffix.group(1).lower()]
            after = after[suffix.end() :]
        percent = bool(re.match(r"\s*(%|percent|per cent|パーセント)", after))
        found.append((m.start(), value, percent))
    return sorted(found)


def parse_value(text):
    """Return (value, is_percent) for the one number of an item's `value`.

    Raises ValueError when the text holds no number or more than one (a range, two figures).
    """
    found = scaled_values(text)
    if not found:
        raise ValueError(f"no number in {text!r}")
    if len(found) > 1:
        raise ValueError(f"more than one number in {text!r}")
    return found[0][1], found[0][2]
