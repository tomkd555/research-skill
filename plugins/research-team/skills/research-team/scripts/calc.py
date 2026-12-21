#!/usr/bin/env python3
"""calc.py - the calc ledger: derive a number from evidence items by script (research-team 3.0).

Used in research-team Step 4, whenever the report states a number no source prints: a growth
rate, a share, a sum, a difference, a product such as a currency conversion, a ratio or a
compound annual growth rate. The inputs are the `value` fields of passing evidence items (or
earlier calc results), read with their scale ("1兆2,000億円" is 1.2e12, "3.4 billion" is 3.4e9),
so the arithmetic is never the writer's. The result is cited in the report as [K1].
Standard library only, no network.

Examples:
    python calc.py --run-dir research/20261024-topic growth_pct E3 E7
    python calc.py --run-dir research/20261024-topic cagr_pct E3 E7 --years 5
    python calc.py --run-dir research/20261024-topic share_pct E4 E9 --label "A's share of the market"
    python calc.py --run-dir research/20261024-topic product E4 E12 --scale E4=1e6
    python calc.py --run-dir research/20261024-topic --list

Operations (inputs in the order given):
    sum         A + B + ...            diff        B - A
    product     A x B x ...            quotient    A / B
    share_pct   A / B x 100            growth_pct  (B - A) / A x 100
    cagr_pct    ((B / A) ^ (1 / years) - 1) x 100, with --years

--scale ID=FACTOR multiplies an input whose unit stands outside its value, such as a table
headed "millions of yen"; the factor is recorded in the ledger line.
Output: one line appended to calcs.jsonl ({"id", "op", "inputs", "values", "parsed",
"scales", "years", "result", "result_text", "text", "label"}) and the line printed. The same
operation on the same inputs returns the id it already has.

Exit codes: 0 = written or listed / 1 = an input cannot be used / 2 = usage or I/O error
"""

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import figure_numbers as fn  # noqa: E402

FORMULA = {
    "sum": "",
    "diff": "{b} - {a}",
    "product": "",
    "quotient": "{a} / {b}",
    "share_pct": "{a} / {b} x 100",
    "growth_pct": "({b} - {a}) / {a} x 100",
    "cagr_pct": "(({b} / {a}) ^ (1 / {years}) - 1) x 100",
}
OPERATIONS = """operations (A and B are the ids in the order given):
  sum        A + B + ...          diff        B - A
  product    A x B x ...          quotient    A / B
  share_pct  A / B x 100          growth_pct  (B - A) / A x 100
  cagr_pct   ((B / A) ^ (1 / years) - 1) x 100, with --years
"""
PAIR_OPS = ("diff", "quotient", "share_pct", "growth_pct", "cagr_pct")


def _configure_stdout():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
        sys.stderr.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass


def read_jsonl(path):
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]


def load_calcs(run_dir):
    """The ledger as {id: calc}, in file order."""
    return {c["id"]: c for c in read_jsonl(os.path.join(run_dir, "calcs.jsonl"))}


def result_text(op, result):
    """The result to 6 significant digits, with a percent sign for the percent operations."""
    text = f"{result:,.6g}" if abs(result) < 1e15 else f"{result:.6g}"
    if "e" in text:
        text = f"{result:,.0f}"
    return text + ("%" if op.endswith("_pct") else "")


def compute(op, values, years):
    a, b = (values + [None, None])[:2]
    if op == "sum":
        return sum(values)
    if op == "product":
        out = 1.0
        for v in values:
            out *= v
        return out
    if op == "diff":
        return b - a
    if op in ("quotient", "share_pct"):
        if b == 0:
            raise ValueError("the second input is 0")
        return a / b * (100 if op == "share_pct" else 1)
    if a == 0:
        raise ValueError("the first input is 0")
    if op == "growth_pct":
        return (b - a) / a * 100
    if a < 0 or b < 0 or (a > 0) != (b > 0):
        raise ValueError("a compound growth rate needs two positive inputs")
    return ((b / a) ** (1 / years) - 1) * 100


def formula(op, ids, years):
    if op in ("sum", "product"):
        return (" + " if op == "sum" else " x ").join(ids)
    return FORMULA[op].format(a=ids[0], b=ids[1], years=f"{years:g}" if years else "")


def input_value(i, evidence, calcs, scales):
    """Return (value text, parsed number) for an evidence id or a calc id."""
    if i in calcs:
        return calcs[i]["result_text"], calcs[i]["result"] * scales.get(i, 1)
    e = evidence.get(i)
    if e is None:
        raise ValueError(f"{i} is not in evidence.jsonl or calcs.jsonl")
    if (e.get("check") or {}).get("status") not in ("pass", "warn"):
        raise ValueError(f"{i} did not pass the check")
    if not isinstance(e.get("value"), str) or not e["value"].strip():
        raise ValueError(f"{i} has no value field")
    value, _ = fn.parse_value(e["value"])
    return e["value"].strip(), value * scales.get(i, 1)


def add(run_dir, op, ids, years, scales, label):
    evidence = {e["id"]: e for e in read_jsonl(os.path.join(run_dir, "evidence.jsonl"))}
    calcs = load_calcs(run_dir)
    if op in PAIR_OPS and len(ids) != 2:
        raise ValueError(f"{op} takes exactly 2 inputs")
    if len(ids) < 2:
        raise ValueError(f"{op} takes at least 2 inputs")
    if op == "cagr_pct" and not (years and years > 0):
        raise ValueError("cagr_pct needs --years, greater than 0")
    years = years if op == "cagr_pct" else None
    for c in calcs.values():
        if (c["op"], c["inputs"], c.get("years"), c.get("scales")) == (
            op,
            ids,
            years,
            scales,
        ):
            print(c["text"])
            return 0
    texts, parsed = zip(*(input_value(i, evidence, calcs, scales) for i in ids))
    result = compute(op, list(parsed), years)
    cid = f"K{max([int(k[1:]) for k in calcs] + [0]) + 1}"
    shown = ", ".join(
        f"{i} = {t}" + (f" x {scales[i]:g}" if i in scales else "")
        for i, t in zip(ids, texts)
    )
    calc = {
        "id": cid,
        "op": op,
        "inputs": ids,
        "values": list(texts),
        "parsed": list(parsed),
        "scales": scales,
        "years": years,
        "result": result,
        "result_text": result_text(op, result),
        "label": label or "",
    }
    calc["text"] = (
        f"{cid} = {calc['result_text']} ({op}: {formula(op, ids, years)}; {shown})"
    )
    with open(os.path.join(run_dir, "calcs.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps(calc, ensure_ascii=False) + "\n")
    print(calc["text"])
    return 0


def parse_scales(pairs):
    scales = {}
    for pair in pairs or []:
        i, _, factor = pair.partition("=")
        try:
            scales[i.strip().upper()] = float(factor)
        except ValueError:
            raise ValueError(f"--scale takes ID=FACTOR, got {pair!r}") from None
    return scales


def main():
    _configure_stdout()
    ap = argparse.ArgumentParser(
        description="Derive a number from evidence items and record it in calcs.jsonl.",
        epilog=OPERATIONS,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument("--run-dir", required=True)
    ap.add_argument("--list", action="store_true", help="print the ledger")
    ap.add_argument("op", nargs="?", choices=sorted(FORMULA))
    ap.add_argument("ids", nargs="*", help="evidence ids (E3) or calc ids (K1)")
    ap.add_argument("--years", type=float, help="the span for cagr_pct")
    ap.add_argument(
        "--scale",
        action="append",
        metavar="ID=FACTOR",
        help="multiply an input whose unit stands outside its value (E4=1e6)",
    )
    ap.add_argument("--label", help="what the result is, in a few words")
    args = ap.parse_args()
    if not os.path.isdir(args.run_dir):
        print(f"error: no such run directory: {args.run_dir}", file=sys.stderr)
        return 2
    try:
        if args.list:
            for c in load_calcs(args.run_dir).values():
                print(c["text"])
            return 0
        if not args.op:
            print("error: give an operation or --list", file=sys.stderr)
            return 2
        return add(
            args.run_dir,
            args.op,
            [i.upper() for i in args.ids],
            args.years,
            parse_scales(args.scale),
            args.label,
        )
    except ValueError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except (OSError, json.JSONDecodeError, KeyError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
