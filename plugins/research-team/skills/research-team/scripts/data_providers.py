"""data_providers.py - the keyless providers of data_search.py and the provider registry.

entity (EDGAR and the EDINET code list), edgar (SEC XBRL facts) and worldbank (World
Development Indicators). Each provider takes the parsed arguments and today's date, prints
what it found and returns (public url or None, status for the query log).
"""

import datetime
import os
import urllib.parse

import data_egov
import data_japan
from data_pages import DataError, get_json, number_text, one_line, present

ANNUAL_FORMS = ("10-K", "10-K/A", "20-F", "20-F/A", "40-F", "40-F/A", "10-KT")


def sec_headers():
    agent = os.environ.get("SEC_USER_AGENT", "").strip()
    return {"User-Agent": agent} if agent else {}


def terms_in(text, terms):
    low = text.lower()
    return all(t.lower() in low for t in terms.split())


def entity_jp(args):
    rows = data_japan.edinet_codes(args.run_dir)
    hits = [
        r
        for r in rows
        if terms_in(
            " ".join(
                str(r.get(k, ""))
                for k in (
                    "提出者名",
                    "提出者名（英字）",
                    "提出者名（ヨミ）",
                    "証券コード",
                    "ＥＤＩＮＥＴコード",
                )
            ),
            args.name,
        )
    ]
    for r in hits[:20]:
        sec = (r.get("証券コード") or "")[:4]
        print(
            " | ".join(
                [
                    f"EDINET code {r.get('ＥＤＩＮＥＴコード', '')}",
                    r.get("提出者名", ""),
                    r.get("提出者名（英字）", ""),
                    f"securities code {sec or 'none'}",
                    f"corporate number {r.get('提出者法人番号') or 'none'}",
                    f"fiscal year end {r.get('決算日') or 'unknown'}",
                    r.get("提出者業種", ""),
                    r.get("上場区分", ""),
                ]
            )
        )
    if len(hits) > 20:
        print(f"... {len(hits) - 20} more; give more of the name")
    if not hits:
        raise DataError(f"no filer in the EDINET code list matches {args.name!r}")
    return data_japan.EDINET_CODELIST, f"{len(hits)} filers"


def entity_us(args):
    url = "https://efts.sec.gov/LATEST/search-index?keysTyped=" + urllib.parse.quote(
        args.name
    )
    hits = (get_json(url, sec_headers()).get("hits") or {}).get("hits") or []
    for h in hits[:20]:
        src = h.get("_source") or {}
        print(
            f"CIK {str(h.get('_id', '')).zfill(10)} | {src.get('entity', '')} | "
            f"tickers {src.get('tickers') or 'none'}"
        )
    if not hits:
        raise DataError(f"no EDGAR filer matches {args.name!r}")
    return url, f"{len(hits)} filers"


def entity(args, today):
    return entity_jp(args) if args.country == "jp" else entity_us(args)


def cik10(cik):
    digits = "".join(c for c in str(cik) if c.isdigit())
    if not digits:
        raise DataError(f"not a CIK: {cik!r}")
    return digits.zfill(10)


def days_between(start, end):
    try:
        return (
            datetime.date.fromisoformat(end) - datetime.date.fromisoformat(start)
        ).days
    except (TypeError, ValueError):
        return None


def wanted_period(fact, periods):
    """Does a fact belong to the periods asked for? An instant (no start) follows its form."""
    span = (
        days_between(fact.get("start"), fact.get("end")) if fact.get("start") else None
    )
    annual_form = fact.get("form") in ANNUAL_FORMS
    if periods == "all":
        return True
    if periods == "annual":
        return annual_form if span is None else span >= 350
    return (not annual_form) if span is None else span <= 100


def latest_per_period(facts):
    """One fact per (start, end): the one filed last, since later filings restate earlier ones."""
    best = {}
    for f in facts:
        key = (f.get("start"), f.get("end"))
        if key not in best or str(f.get("filed", "")) > str(best[key].get("filed", "")):
            best[key] = f
    return sorted(best.values(), key=lambda f: str(f.get("end", "")), reverse=True)


def period_text(fact):
    if fact.get("start"):
        return f"{fact['start']} to {fact.get('end')}"
    return f"as of {fact.get('end')}"


def edgar_search(args, cik):
    url = f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"
    data = get_json(url, sec_headers())
    rows = []
    for taxonomy, tags in (data.get("facts") or {}).items():
        for tag, body in tags.items():
            label = body.get("label") or ""
            if not terms_in(f"{tag} {label}", args.search):
                continue
            facts = [
                (unit, f)
                for unit, fs in (body.get("units") or {}).items()
                for f in fs
                if wanted_period(f, "annual")
            ]
            if not facts:
                continue
            unit, last = max(facts, key=lambda uf: str(uf[1].get("end", "")))
            rows.append(
                (
                    str(last.get("end", "")),
                    f"{taxonomy}:{tag} | {label} | latest annual: {period_text(last)}, "
                    f"{number_text(last.get('val'))} {unit}",
                )
            )
    rows.sort(reverse=True)
    print(f"{data.get('entityName', '')} (CIK {cik}): {len(rows)} concepts match")
    for _, line in rows[: args.show]:
        print(line)
    if not rows:
        raise DataError(f"no concept of CIK {cik} matches {args.search!r}")
    return url, f"{len(rows)} concepts"


def edgar_concept(args, cik, tag):
    taxonomy = args.taxonomy
    if ":" in tag:
        taxonomy, tag = tag.split(":", 1)
    url = f"https://data.sec.gov/api/xbrl/companyconcept/CIK{cik}/{taxonomy}/{tag}.json"
    data = get_json(url, sec_headers())
    entity_name = data.get("entityName") or f"CIK {cik}"
    label = data.get("label") or tag
    points = []
    for unit, facts in (data.get("units") or {}).items():
        for f in latest_per_period(
            [f for f in facts if wanted_period(f, args.periods)]
        ):
            value = f"{number_text(f.get('val'))} {unit}"
            period = period_text(f)
            points.append(
                {
                    "line": f"{entity_name} (CIK {cik}) | {label} [{taxonomy}:{tag}] | "
                    f"{period} | {value} | form {f.get('form')} filed {f.get('filed')} "
                    f"(accession {f.get('accn')})",
                    "item": {
                        "title": f"{entity_name}: {label}, XBRL facts filed with the SEC",
                        "publisher": "SEC EDGAR",
                        "date": str(f.get("filed") or "unknown"),
                        "grade": "A",
                        "cluster": f"sec.gov/cik{cik}",
                        "kind": "figure",
                        "value": value,
                        "metric": f"{label} ({taxonomy}:{tag})",
                        "scope": f"{entity_name}, as reported in its SEC filings",
                        "period": period,
                        "status": "actual",
                        "originator": entity_name,
                    },
                }
            )
    title = f"{entity_name}: {label} ({taxonomy}:{tag}), {args.periods} periods"
    return url, present(args, args.run_dir, url, "edgar", title, points)


def edgar(args, today):
    cik = cik10(args.cik)
    if args.search:
        return edgar_search(args, cik)
    if not args.concept:
        raise DataError("edgar takes --search TERMS or --concept TAG")
    url = status = None
    for tag in args.concept:
        url, status = edgar_concept(args, cik, tag)
    return url, status


def worldbank_search(args):
    url = "https://api.worldbank.org/v2/indicator?format=json&source=2&per_page=20000"
    data = get_json(url)
    rows = data[1] if isinstance(data, list) and len(data) > 1 and data[1] else []
    hits = [r for r in rows if terms_in(f"{r.get('id')} {r.get('name')}", args.search)]
    for r in hits[: args.show]:
        print(f"{r.get('id')} | {one_line(r.get('name', ''))}")
    if len(hits) > args.show:
        print(f"... {len(hits) - args.show} more; add a term")
    if not hits:
        raise DataError(f"no World Development Indicator matches {args.search!r}")
    return url, f"{len(hits)} indicators"


def worldbank(args, today):
    if args.search:
        return worldbank_search(args)
    if not (args.country and args.indicator):
        raise DataError(
            "worldbank takes --search TERMS or --country CODES --indicator CODE"
        )
    countries = ";".join(c.strip() for c in args.country.split(",") if c.strip())
    url = (
        f"https://api.worldbank.org/v2/country/{countries}/indicator/{args.indicator}"
        "?format=json&per_page=1000" + (f"&date={args.years}" if args.years else "")
    )
    data = get_json(url)
    if not isinstance(data, list) or len(data) < 2 or not data[1]:
        message = data[0].get("message") if isinstance(data, list) and data else data
        raise DataError(f"the World Bank returned no data ({message})")
    updated = str(data[0].get("lastupdated") or "unknown")
    points = []
    for r in data[1]:
        if r.get("value") is None:
            continue
        name = (r.get("indicator") or {}).get("value", args.indicator)
        country = (r.get("country") or {}).get("value", "")
        iso = r.get("countryiso3code") or ""
        value = number_text(r["value"])
        points.append(
            {
                "line": f"{country} ({iso}) | {name} [{args.indicator}] | {r.get('date')} | "
                f"{value} | World Development Indicators, last updated {updated}",
                "item": {
                    "title": f"{name} ({args.indicator}), World Development Indicators",
                    "publisher": "World Bank",
                    "date": updated,
                    "grade": "A",
                    "cluster": "worldbank.org",
                    "kind": "figure",
                    "value": value,
                    "metric": f"{name} ({args.indicator})",
                    "scope": country,
                    "period": str(r.get("date")),
                    "status": "actual",
                    "originator": "World Bank",
                },
            }
        )
    title = f"World Development Indicators: {args.indicator}, {args.country}"
    return url, present(args, args.run_dir, url, "worldbank", title, points)


PROVIDERS = {
    "entity": entity,
    "edgar": edgar,
    "worldbank": worldbank,
    "egov": data_egov.egov,
    "edinet": data_japan.edinet,
    "estat": data_japan.estat,
}
