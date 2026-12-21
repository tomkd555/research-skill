"""data_egov.py - the e-Gov law API provider of data_search.py.

The text and the amendment status of a law, one line per paragraph and per item, with no
key. The API returns the articles and the supplementary provisions; the forms (様式) and
their notes are not in its text.
"""

import re
import urllib.parse

from data_pages import DataError, get_json, one_line, present

EGOV = "https://laws.e-gov.go.jp/api/2"


def law_row(entry):
    info, rev = entry.get("law_info") or {}, entry.get("revision_info") or {}
    return " | ".join(
        [
            f"law id {info.get('law_id')}",
            str(rev.get("law_title")),
            str(info.get("law_num")),
            f"promulgated {info.get('promulgation_date')}",
            f"last amendment in force {rev.get('amendment_enforcement_date')}",
            f"status {rev.get('current_revision_status')}",
            f"repeal {rev.get('repeal_status')}",
        ]
    )


def node_text(node):
    """The text under a node of the law tree, ruby readings dropped."""
    if isinstance(node, str):
        return node
    if not isinstance(node, dict) or node.get("tag") == "Rt":
        return ""
    return "".join(node_text(c) for c in node.get("children") or [])


def child(node, tag):
    for c in node.get("children") or []:
        if isinstance(c, dict) and c.get("tag") == tag:
            return c
    return None


def children(node, tag):
    return [
        c
        for c in node.get("children") or []
        if isinstance(c, dict) and c.get("tag") == tag
    ]


def item_lines(node, prefix, level=0):
    """One line per item of a paragraph, its sub-items on lines of their own."""
    tag = "Item" if level == 0 else f"Subitem{level}"
    out = []
    for it in children(node, tag):
        title = one_line(node_text(child(it, f"{tag}Title") or ""))
        sentence = one_line(node_text(child(it, f"{tag}Sentence") or ""))
        here = f"{prefix} {title}".strip()
        if sentence:
            out.append(f"{here}: {sentence}")
        out += item_lines(it, here, level + 1)
    return out


def paragraph_lines(par, prefix):
    num = (par.get("attr") or {}).get("Num") or "1"
    here = f"{prefix} 第{num}項"
    sentence = one_line(node_text(child(par, "ParagraphSentence") or ""))
    out = [f"{here}: {sentence}"] if sentence else []
    return out + item_lines(par, here)


def article_lines(article, prefix):
    title = one_line(node_text(child(article, "ArticleTitle") or ""))
    caption = one_line(node_text(child(article, "ArticleCaption") or ""))
    here = f"{prefix} {title}{caption}"
    out = []
    for par in children(article, "Paragraph"):
        out += paragraph_lines(par, here)
    return out


def supplementary_lines(node, prefix):
    amend = (node.get("attr") or {}).get("AmendLawNum")
    return law_lines(node, f"{prefix} 附則" + (f"({amend})" if amend else ""))


def law_lines(node, prefix):
    """The lines of the provisions under a node: one per paragraph and per item."""
    out = []
    for c in node.get("children") or []:
        if isinstance(c, dict):
            out += LINES_OF.get(c.get("tag"), law_lines)(c, prefix)
    return out


# How each element of a law's text becomes lines; any other element is walked through.
LINES_OF = {
    "TOC": lambda node, prefix: [],
    "SupplProvision": supplementary_lines,
    "Article": article_lines,
    "Paragraph": paragraph_lines,
}


def egov_law(args):
    url = f"{EGOV}/law_data/{urllib.parse.quote(args.law)}?law_full_text_format=json"
    data = get_json(url)
    info, rev = data.get("law_info") or {}, data.get("revision_info") or {}
    title = rev.get("law_title") or args.law
    if not data.get("law_full_text"):
        raise DataError(f"e-Gov returned no text for {args.law!r}")
    head = (
        f"{title} | 法令番号 {info.get('law_num')} | 公布 {info.get('promulgation_date')} | "
        f"最終改正施行 {rev.get('amendment_enforcement_date')} "
        f"({rev.get('amendment_law_title')} {rev.get('amendment_law_num')}) | "
        f"status {rev.get('current_revision_status')} | repeal {rev.get('repeal_status')}"
    )
    date = str(
        rev.get("amendment_enforcement_date")
        or info.get("promulgation_date")
        or "unknown"
    )
    item = {
        "title": f"{title} ({info.get('law_num')})",
        "publisher": "e-Gov 法令検索 (デジタル庁)",
        "date": date,
        "grade": "A",
        "cluster": "laws.e-gov.go.jp",
        "kind": "fact",
    }
    lines = [head] + law_lines(data["law_full_text"], title)
    points = [{"line": line, "item": item} for line in lines]
    view = f"https://laws.e-gov.go.jp/law/{info.get('law_id')}"
    return url, present(args, args.run_dir, url, "egov", title, points, view)


def egov(args, today):
    if args.law:
        return egov_law(args)
    if args.search:
        url = f"{EGOV}/laws?law_title={urllib.parse.quote(args.search)}&limit=20"
        data = get_json(url)
        for entry in data.get("laws") or []:
            print(law_row(entry))
        count = data.get("total_count", 0)
    elif args.keyword:
        url = f"{EGOV}/keyword?keyword={urllib.parse.quote(args.keyword)}&limit=10"
        data = get_json(url)
        for entry in data.get("items") or []:
            print(law_row(entry))
            for s in (entry.get("sentences") or [])[:3]:
                print("    " + re.sub(r"</?span>", "", str(s.get("text", ""))))
        count = data.get("total_count", 0)
    else:
        raise DataError("egov takes --search TITLE, --keyword WORD or --law ID")
    if not count:
        raise DataError("no law matches")
    print(f"{count} laws match; --law LAW_ID caches the text of one")
    return url, f"{count} laws"
