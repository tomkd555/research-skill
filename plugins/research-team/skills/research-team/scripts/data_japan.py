"""data_japan.py - the Japanese providers of data_search.py.

egov (e-Gov law API: the text and amendment status of a law, no key), edinet (EDINET API
version 2: the XBRL facts of a filing as the API's CSV conversion, EDINET_API_KEY) and estat
(e-Stat API 3.0, ESTAT_APP_ID). The key travels in the request only; the URL a page is cached
and cited under carries none.
"""

import calendar
import concurrent.futures
import csv
import datetime
import io
import json
import os
import re
import urllib.parse
import zipfile

from data_pages import (
    DataError,
    as_list,
    env_key,
    get_json,
    http_get,
    number_text,
    one_line,
    present,
    text_of,
)

EGOV = "https://laws.e-gov.go.jp/api/2"
EDINET = "https://api.edinet-fsa.go.jp/api/v2"
ESTAT = "https://api.e-stat.go.jp/rest/3.0/app/json"
EDINET_CODELIST = (
    "https://disclosure2dl.edinet-fsa.go.jp/searchdocument/codelist/Edinetcode.zip"
)
NUMERIC_RE = re.compile(r"^-?\d+(\.\d+)?$")
TEXT_MAX = 300  # a longer value is a text block of the filing, left to the web route


# ---------------------------------------------------------------- e-Gov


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


def law_lines(node, prefix):
    """The lines of the provisions under a node: one per paragraph and per item."""
    out = []
    for c in node.get("children") or []:
        if not isinstance(c, dict):
            continue
        tag = c.get("tag")
        if tag == "TOC":
            continue
        if tag == "SupplProvision":
            amend = (c.get("attr") or {}).get("AmendLawNum")
            out += law_lines(c, f"{prefix} 附則" + (f"({amend})" if amend else ""))
        elif tag == "Article":
            title = one_line(node_text(child(c, "ArticleTitle") or ""))
            caption = one_line(node_text(child(c, "ArticleCaption") or ""))
            here = f"{prefix} {title}{caption}"
            for par in children(c, "Paragraph"):
                out += paragraph_lines(par, here)
        elif tag == "Paragraph":
            out += paragraph_lines(c, prefix)
        else:
            out += law_lines(c, prefix)
    return out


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


# ---------------------------------------------------------------- EDINET


def edinet_codes(run_dir):
    """The rows of the EDINET code list as dicts, downloaded once per run directory."""
    path = os.path.join(run_dir, "pages", "_edinetcode.csv")
    if not os.path.exists(path):
        body, _ = http_get(EDINET_CODELIST)
        try:
            with zipfile.ZipFile(io.BytesIO(body)) as z:
                text = z.read(z.namelist()[0]).decode("cp932", "replace")
        except (zipfile.BadZipFile, IndexError) as exc:
            raise DataError(f"the EDINET code list is unreadable ({exc})") from None
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8", newline="") as f:
            f.write(text)
    with open(path, encoding="utf-8", newline="") as f:
        lines = f.read().splitlines()
    return list(csv.DictReader(lines[1:]))  # the first line is the download note


def fiscal_year_end(run_dir, code, today):
    """The filer's latest fiscal year end at least 60 days before today, or None."""
    row = next(
        (r for r in edinet_codes(run_dir) if r.get("ＥＤＩＮＥＴコード") == code), None
    )
    m = re.match(r"(\d+)月(\d+)日", (row or {}).get("決算日") or "")
    if not m:
        return None
    month, day = int(m.group(1)), int(m.group(2))
    for year in (today.year, today.year - 1, today.year - 2):
        end = datetime.date(year, month, min(day, calendar.monthrange(year, month)[1]))
        if end + datetime.timedelta(days=60) <= today:
            return end
    return None


def scan_window(args, today):
    """The filing dates to scan, newest first."""
    until = datetime.date.fromisoformat(args.until) if args.until else None
    since = datetime.date.fromisoformat(args.since) if args.since else None
    if not (since and until):
        end = fiscal_year_end(args.run_dir, args.edinet_code, today)
        if end and args.doc_type in ("120", "130"):
            # an annual report is due within 3 months of the fiscal year end
            since = since or end + datetime.timedelta(days=45)
            until = until or min(today, end + datetime.timedelta(days=110))
        else:
            until = until or today
            since = since or until - datetime.timedelta(days=100)
    if since > until:
        raise DataError(f"--since {since} is after --until {until}")
    days = (until - since).days
    if days > 400:
        raise DataError(
            "the window is longer than 400 days; narrow --since and --until"
        )
    return [until - datetime.timedelta(days=k) for k in range(days + 1)]


def edinet_day(date, key):
    public = f"{EDINET}/documents.json?date={date.isoformat()}&type=2"
    data = get_json(
        f"{public}&Subscription-Key={urllib.parse.quote(key)}", None, public
    )
    if "metadata" not in data:  # a refused key answers HTTP 200 with StatusCode 401
        raise DataError(f"EDINET refused the request: {data.get('message') or data}")
    if str(data["metadata"].get("status")) != "200":
        raise DataError(f"EDINET answered {data['metadata'].get('message')} for {date}")
    return data.get("results") or []


def edinet_list(args, today, key):
    dates = scan_window(args, today)
    found = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=4) as pool:
        for k in range(0, len(dates), 8):
            for results in pool.map(lambda d: edinet_day(d, key), dates[k : k + 8]):
                found += [
                    r
                    for r in results
                    if r.get("edinetCode") == args.edinet_code
                    and (
                        args.doc_type == "all" or r.get("docTypeCode") == args.doc_type
                    )
                    and r.get("withdrawalStatus") in (None, "0")
                ]
            if found and args.doc_type != "all":
                break  # the newest matching document is enough
    for r in found:
        print(
            f"doc {r.get('docID')} | {r.get('filerName')} | {r.get('docDescription')} | "
            f"period {r.get('periodStart')} to {r.get('periodEnd')} | "
            f"submitted {r.get('submitDateTime')} | type {r.get('docTypeCode')} | "
            f"csv {'yes' if r.get('csvFlag') == '1' else 'no'}"
        )
    if not found:
        raise DataError(
            f"no document of type {args.doc_type} from {args.edinet_code} between "
            f"{dates[-1]} and {dates[0]}; set --since and --until"
        )
    print("--doc DOC_ID caches the XBRL facts of one (a document with csv yes)")
    return f"{EDINET}/documents.json", f"{len(found)} documents"


def edinet_rows(body):
    """The rows of the filing's CSV files as dicts; the audit report's files are left out."""
    try:
        z = zipfile.ZipFile(io.BytesIO(body))
    except zipfile.BadZipFile as exc:
        raise DataError(f"EDINET returned no ZIP ({exc})") from None
    rows = []
    with z:
        for name in sorted(z.namelist()):
            base = os.path.basename(name)
            if not base.lower().endswith(".csv") or base.startswith("jpaud"):
                continue
            text = z.read(name).decode("utf-16", "replace")
            rows += list(csv.DictReader(io.StringIO(text), delimiter="\t"))
    return rows


def dei(rows, element):
    for r in rows:
        if (r.get("要素ID") or "").endswith(element):
            return one_line(r.get("値") or "")
    return ""


def edinet_doc(args, key):
    url = f"{EDINET}/documents/{urllib.parse.quote(args.doc)}?type=5"
    body, ctype = http_get(
        f"{url}&Subscription-Key={urllib.parse.quote(key)}", None, url
    )
    if "json" in ctype:  # an error answers HTTP 200 with a JSON body
        try:
            message = json.loads(body.decode("utf-8-sig"))
        except (UnicodeDecodeError, json.JSONDecodeError):
            message = body[:200]
        raise DataError(f"EDINET returned no CSV for {args.doc}: {message}")
    rows = edinet_rows(body)
    filer = (
        dei(rows, ":FilerNameInJapaneseDEI")
        or dei(rows, ":CompanyNameCoverPage")
        or f"document {args.doc}"
    )
    code = dei(rows, ":EDINETCodeDEI") or args.doc
    year_end = dei(rows, ":CurrentFiscalYearEndDateDEI")
    filed = dei(rows, ":FilingDateCoverPage")
    date = filed if re.fullmatch(r"\d{4}-\d{2}-\d{2}", filed) else "unknown"
    points, skipped = [], 0
    for r in rows:
        raw = (r.get("値") or "").strip()
        if not raw or len(raw) > TEXT_MAX:
            skipped += 1
            continue
        numeric = bool(NUMERIC_RE.match(raw))
        unit = (r.get("単位") or "").strip()
        value = number_text(raw) + (
            f" {unit}" if numeric and unit not in ("", "－", "-") else ""
        )
        label, element = one_line(r.get("項目名") or ""), r.get("要素ID") or ""
        when = ", ".join(
            x
            for x in (r.get("相対年度"), r.get("連結・個別"), r.get("期間・時点"))
            if x
        )
        point = {
            "line": f"{filer} {args.doc} | {label} [{element}] | {when} "
            f"[{r.get('コンテキストID')}] | {value}",
            "item": {
                "title": f"{filer} 有価証券報告書等 {args.doc} (EDINET, XBRL)",
                "publisher": "EDINET (金融庁)",
                "date": date,
                "grade": "A",
                "cluster": f"edinet:{code}",
                "kind": "figure" if numeric else "fact",
            },
        }
        if numeric:
            point["item"].update(
                {
                    "value": value,
                    "metric": f"{label} ({element})",
                    "scope": f"{filer}, {r.get('連結・個別') or 'basis not stated'}",
                    "period": when
                    + (f"; current fiscal year ends {year_end}" if year_end else ""),
                    "status": "actual",
                    "originator": filer,
                }
            )
        points.append(point)
    view = f"https://disclosure2.edinet-fsa.go.jp/WZEK0040.aspx?{args.doc}"
    status = present(
        args, args.run_dir, url, "edinet", f"{filer} {args.doc}", points, view
    )
    if skipped:
        print(
            f"{skipped} empty or text-block rows left out; read those in the filing itself"
        )
    return url, status


def edinet(args, today):
    key = env_key("EDINET_API_KEY", "EDINET")
    if args.doc:
        return edinet_doc(args, key)
    if args.edinet_code:
        return edinet_list(args, today, key)
    raise DataError("edinet takes --edinet-code CODE or --doc DOC_ID")


# ---------------------------------------------------------------- e-Stat


def estat_call(method, params, key):
    public = f"{ESTAT}/{method}?" + urllib.parse.urlencode(params)
    data = get_json(f"{public}&appId={urllib.parse.quote(key)}", None, public)
    root = data.get("GET_STATS_LIST") or data.get("GET_STATS_DATA") or {}
    result = root.get("RESULT") or {}
    if int(result.get("STATUS", 100)) >= 100:
        raise DataError(f"e-Stat refused the request: {result.get('ERROR_MSG')}")
    return public, root


def estat_search(args, key):
    url, root = estat_call(
        "getStatsList", {"searchWord": args.search, "limit": 30}, key
    )
    tables = as_list((root.get("DATALIST_INF") or {}).get("TABLE_INF"))
    for t in tables:
        print(
            " | ".join(
                [
                    f"table {t.get('@id')}",
                    text_of(t.get("STAT_NAME")),
                    one_line(text_of(t.get("TITLE"))),
                    f"cycle {text_of(t.get('CYCLE'))}",
                    f"survey {text_of(t.get('SURVEY_DATE'))}",
                    f"updated {text_of(t.get('UPDATED_DATE'))}",
                    text_of(t.get("GOV_ORG")),
                ]
            )
        )
    if not tables:
        raise DataError(f"no e-Stat table matches {args.search!r}")
    print("--table ID --meta prints a table's dimensions; --table ID caches its values")
    return url, f"{len(tables)} tables"


def class_maps(stat):
    """{dimension id: (dimension name, {code: (name, unit)})} from CLASS_INF."""
    maps = {}
    for obj in as_list((stat.get("CLASS_INF") or {}).get("CLASS_OBJ")):
        maps[obj.get("@id")] = (
            obj.get("@name", ""),
            {
                c.get("@code"): (c.get("@name", ""), c.get("@unit", ""))
                for c in as_list(obj.get("CLASS"))
            },
        )
    return maps


def estat_table(args, key):
    params = {"statsDataId": args.table, "limit": 1 if args.meta else args.limit}
    for pair in args.filter or []:
        k, _, v = pair.partition("=")
        params[k.strip()] = v.strip()
    url, root = estat_call("getStatsData", params, key)
    stat = root.get("STATISTICAL_DATA") or {}
    table = stat.get("TABLE_INF") or {}
    name = f"{text_of(table.get('STAT_NAME'))} {one_line(text_of(table.get('TITLE')))}".strip()
    maps = class_maps(stat)
    if args.meta:
        print(f"table {args.table}: {name}")
        for dim, (dim_name, codes) in maps.items():
            shown = ", ".join(f"{c}={n}" for c, (n, _) in list(codes.items())[:15])
            print(f"{dim} ({dim_name}), {len(codes)} codes: {shown}")
        print("filter with --filter cdCat01=CODE, cdArea=CODE, cdTime=CODE, cdTab=CODE")
        return url, f"{len(maps)} dimensions"
    org = text_of(table.get("GOV_ORG")) or "e-Stat"
    date = str(text_of(table.get("UPDATED_DATE")) or text_of(table.get("OPEN_DATE")))[
        :10
    ]
    points, skipped = [], 0
    for v in as_list((stat.get("DATA_INF") or {}).get("VALUE")):
        raw = str(v.get("$", "")).strip()
        if not NUMERIC_RE.match(raw):
            skipped += 1  # a table's own symbol for a missing or suppressed cell
            continue
        parts, measured = [], []
        unit, period, scope = v.get("@unit", ""), "", "Japan"
        for dim, (dim_name, codes) in maps.items():
            code = v.get("@" + dim)
            if code is None:
                continue
            label, class_unit = codes.get(code, (code, ""))
            unit = unit or class_unit
            parts.append(f"{dim_name}: {label}")
            if dim == "time":
                period = label
            elif dim == "area":
                scope = label
            else:
                measured.append(f"{dim_name}: {label}")
        value = number_text(raw) + (f" {unit}" if unit else "")
        points.append(
            {
                "line": f"{name} [{args.table}] | " + " | ".join(parts) + f" | {value}",
                "item": {
                    "title": f"{name} (e-Stat {args.table})",
                    "publisher": "e-Stat (政府統計の総合窓口)",
                    "date": (
                        date if re.fullmatch(r"\d{4}-\d{2}-\d{2}", date) else "unknown"
                    ),
                    "grade": "A",
                    "cluster": "e-stat.go.jp",
                    "kind": "figure",
                    "value": value,
                    "metric": "; ".join(measured) or name,
                    "scope": scope,
                    "period": period or "see the line",
                    "status": "actual",
                    "originator": org,
                },
            }
        )
    view = f"https://www.e-stat.go.jp/dbview?sid={args.table}"
    status = present(args, args.run_dir, url, "estat", name, points, view)
    info = stat.get("RESULT_INF") or {}
    if info.get("NEXT_KEY"):
        print(
            f"the table has {info.get('TOTAL_NUMBER')} values and this page holds the first "
            f"{args.limit}; narrow with --filter"
        )
    if skipped:
        print(f"{skipped} cells hold a symbol in place of a number and were left out")
    return url, status


def estat(args, today):
    key = env_key("ESTAT_APP_ID", "e-Stat")
    if args.table:
        return estat_table(args, key)
    if args.search:
        return estat_search(args, key)
    raise DataError("estat takes --search WORDS or --table ID")
