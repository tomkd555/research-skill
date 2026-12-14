"""citation_cli.py - the command line of citation_verifier.py: its parser and its summary print."""

import argparse
import json


def build_parser(default_timeout, default_workers, request_interval):
    """The argument parser; the defaults and the request interval appear in the help text."""
    parser = argparse.ArgumentParser(
        description="Machine verification of the citations in evidence_log.json "
        "(URL reachability, DOI/arXiv resolution, quote matching)"
    )
    parser.add_argument("log", nargs="?", help="path to evidence_log.json")
    parser.add_argument(
        "--only", help="comma-separated evidence IDs to verify (e.g. E1,E3)"
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=default_timeout,
        help=f"HTTP timeout in seconds (default {default_timeout:.0f})",
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        help="use no network and record every check as skipped",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=default_workers,
        help=f"how many checks run in parallel (default {default_workers}; "
        f"1 runs them serially). The "
        f"{request_interval[0]}-{request_interval[1]}s interval between "
        f"requests to one host holds in parallel too",
    )
    parser.add_argument("--json", action="store_true", help="print JSON")
    parser.add_argument(
        "--output",
        default=None,
        help="where to write citation_check.json "
        "(default: the directory of the input file)",
    )
    parser.add_argument(
        "--pages-dir",
        default=None,
        help="fetch_page.py's page cache, matched when the live page "
        "differs and read for file:// sources "
        "(default: pages/ beside the input file)",
    )
    parser.add_argument(
        "--retry-warn",
        action="store_true",
        help="after the main pass, re-request once every WARN result "
        "that might have been transient network trouble",
    )
    parser.add_argument(
        "--sample", action="store_true", help="print a sample evidence ledger and exit"
    )
    return parser


def print_summary(summary, output_path, as_json):
    """Print the verdict summary: the JSON with --json, else one line per evidence ID."""
    if as_json:
        print(json.dumps(summary, ensure_ascii=False, indent=2))
    else:
        print(
            f"verdict: {summary['verdict']} ({summary['checked_count']} checked / "
            f"CRITICAL {summary['critical_count']} / WARN {summary['warn_count']})"
        )
        print(f"output: {output_path}")
        for r in summary["results"]:
            print(
                f"  [{r['severity']}] {r['id']}: url={r['url_status']} doi={r['doi_status']} "
                f"arxiv={r['arxiv_status']} quote={r['quote_match']}"
            )
            if r["archive"]:
                print(
                    f"      archive: {r['archive']['wayback_url']} ({r['archive']['timestamp']})"
                )
