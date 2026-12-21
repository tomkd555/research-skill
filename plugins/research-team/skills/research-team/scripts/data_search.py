#!/usr/bin/env python3
"""data_search.py - query a structured data source and cache the answer as a page (research-team 3.0).

The collector's `data` route, beside WebSearch and fetch_page.py. A filing, an official
statistic or the text of a law is read from its API, so no number is taken from a table a
page extractor flattened. Each answer is written to {RUN_DIR}/pages/ as a data page, one data
point per line, under the API URL (the key removed). The collector quotes one line of it, and
check.py matches that quote against the page like any other. Standard library only.

Providers:
    entity     name to identifier: EDINET code, securities code and corporate number (Japan,
               from the EDINET code list) or CIK (United States, from EDGAR). No key.
    edgar      SEC EDGAR XBRL facts of a US filer. No key; SEC_USER_AGENT sets the declared
               client when the default is refused.
    worldbank  World Development Indicators. No key.
    egov       e-Gov law API: the text and the amendment status of a Japanese law. No key.
    edinet     EDINET filings of a Japanese filer (annual securities report and others), from
               the CSV the API converts the XBRL to. Needs EDINET_API_KEY.
    estat      e-Stat, the portal of Japanese official statistics. Needs ESTAT_APP_ID.

Examples:
    python data_search.py --run-dir RUN entity "トヨタ自動車"
    python data_search.py --run-dir RUN entity "Apple" --country us
    python data_search.py --run-dir RUN edgar --cik 320193 --search revenue
    python data_search.py --run-dir RUN edgar --cik 320193 --concept RevenueFromContractWithCustomerExcludingAssessedTax --stub SQ2
    python data_search.py --run-dir RUN worldbank --search "GDP per capita"
    python data_search.py --run-dir RUN worldbank --country JPN,USA --indicator NY.GDP.MKTP.CD --years 2019:2024
    python data_search.py --run-dir RUN egov --search "個人情報の保護に関する法律"
    python data_search.py --run-dir RUN egov --law 415AC0000000057 --match 仮名加工情報
    python data_search.py --run-dir RUN edinet --edinet-code E02144
    python data_search.py --run-dir RUN edinet --doc S100ABCD --match 売上高 --stub SQ2
    python data_search.py --run-dir RUN estat --search "家計調査 ペットフード"
    python data_search.py --run-dir RUN estat --table 0003348423 --meta
    python data_search.py --run-dir RUN estat --table 0003348423 --filter cdCat01=010920070 --match 2024年

A query that writes a page prints the page path, its URL, the line count and the lines that
--match selects (every term of --match must be in the line; 30 lines at most, --show N for
more). --stub SQn prints those lines as evidence items with every field filled but `claim`
and `stance`, for the collector to complete. Every query adds one line to
{RUN_DIR}/pages/data_log.jsonl, from which report_check.py lists the data sources used and
skipped.

Exit codes: 0 = answered / 1 = nothing found or the source refused / 2 = usage or I/O error /
3 = the provider needs a key that is not set (use the web route instead)
"""

import argparse
import datetime
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import data_providers as dp  # noqa: E402
from data_pages import DataError, MissingKey, log_query  # noqa: E402


def _configure_stdout():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass


def build_parser():
    ap = argparse.ArgumentParser(
        description="Query a structured data source and cache the answer as a page."
    )
    ap.add_argument("--run-dir", required=True)
    sub = ap.add_subparsers(dest="provider", required=True)

    def common(p):
        p.add_argument(
            "--match", help="terms a printed line must contain (space-separated)"
        )
        p.add_argument("--show", type=int, default=30, help="most lines to print")
        p.add_argument(
            "--stub", metavar="SQn", help="print the lines as evidence items"
        )

    p = sub.add_parser("entity", help="name to identifier")
    p.add_argument("name")
    p.add_argument("--country", choices=("jp", "us"), default="jp")

    p = sub.add_parser("edgar", help="SEC EDGAR XBRL facts")
    p.add_argument("--cik", required=True)
    p.add_argument(
        "--search", help="list the concepts whose tag or label has these terms"
    )
    p.add_argument("--concept", action="append", help="a concept tag; repeatable")
    p.add_argument("--taxonomy", default="us-gaap")
    p.add_argument(
        "--periods", choices=("annual", "quarterly", "all"), default="annual"
    )
    common(p)

    p = sub.add_parser("worldbank", help="World Development Indicators")
    p.add_argument("--search", help="list the indicators whose name has these terms")
    p.add_argument("--country", help="ISO codes separated by commas, such as JPN,USA")
    p.add_argument("--indicator", help="an indicator code")
    p.add_argument("--years", help="a range such as 2015:2024")
    common(p)

    p = sub.add_parser("egov", help="e-Gov law API")
    p.add_argument("--search", help="list the laws whose title has this text")
    p.add_argument("--keyword", help="list the laws whose text has this keyword")
    p.add_argument("--law", help="a law id or law number: cache its text")
    common(p)

    p = sub.add_parser("edinet", help="EDINET filings (needs EDINET_API_KEY)")
    p.add_argument("--edinet-code", help="list the filer's documents")
    p.add_argument(
        "--doc-type", default="120", help="120 annual report, 160 semi-annual"
    )
    p.add_argument("--since", help="first filing date to scan, YYYY-MM-DD")
    p.add_argument("--until", help="last filing date to scan, YYYY-MM-DD")
    p.add_argument("--doc", help="a document id: cache its XBRL facts")
    common(p)

    p = sub.add_parser("estat", help="e-Stat statistics (needs ESTAT_APP_ID)")
    p.add_argument("--search", help="list the tables that match these words")
    p.add_argument("--table", help="a statsDataId: cache its values")
    p.add_argument("--meta", action="store_true", help="print the table's dimensions")
    p.add_argument(
        "--filter", action="append", metavar="KEY=VALUE", help="cdCat01=... etc."
    )
    p.add_argument("--limit", type=int, default=3000)
    common(p)
    return ap


def main():
    _configure_stdout()
    args = build_parser().parse_args()
    if not os.path.isdir(args.run_dir):
        print(f"error: no such run directory: {args.run_dir}", file=sys.stderr)
        return 2
    query = " ".join(
        f"{k}={v}"
        for k, v in sorted(vars(args).items())
        if k not in ("run_dir", "provider", "show", "stub")
        and v not in (None, False, [])
    )
    today = datetime.date.today()
    try:
        url, status = dp.PROVIDERS[args.provider](args, today)
    except MissingKey as exc:
        log_query(args.run_dir, args.provider, query, f"skipped: {exc}", "")
        print(f"unavailable: {exc}; collect this from the web route", file=sys.stderr)
        return 3
    except DataError as exc:
        log_query(args.run_dir, args.provider, query, f"failed: {exc}", "")
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except (OSError, json.JSONDecodeError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    log_query(args.run_dir, args.provider, query, status, url or "")
    return 0


if __name__ == "__main__":
    sys.exit(main())
