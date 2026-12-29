"""Filesystem and terminal boundary. No domain arithmetic lives here."""

import argparse
import csv
import json
import sys
from pathlib import Path

from .packet import compare
from .validation import InputError, require


def _unique(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, f"Duplicate JSON key {key!r}")
        result[key] = value
    return result


def _invalid(value):
    raise InputError(f"Invalid JSON number {value!r}")


def decode(raw):
    return json.loads(raw, object_pairs_hook=_unique, parse_constant=_invalid)


def read_json(path):
    return decode(path.read_text(encoding="utf-8-sig"))


def emit(result):
    payload = json.dumps(result, ensure_ascii=False, allow_nan=False)
    sys.stdout.buffer.write((payload + "\n").encode("utf-8"))


def packet_main(argv=None):
    parser = argparse.ArgumentParser(description="Compare one-aisle policies in modeled seconds")
    parser.add_argument("case", type=Path)
    args = parser.parse_args(argv)
    try:
        folder = args.case.resolve(strict=True)
        require(folder.is_dir(), "Supply a directory containing input.json")
        source = folder / "input.json"
        require(source.resolve() == source and source.is_file(), "Expected a local input.json")
        require(
            all(item == source or item.is_dir() for item in folder.iterdir()),
            "Unknown file in input directory. Only input.json is supported",
        )
        emit(compare(read_json(source)))
        return 0
    except (OSError, ValueError, RecursionError) as error:
        print(f"Cannot simulate this packet. {error}", file=sys.stderr)
        return 2


def _arguments():
    parser = argparse.ArgumentParser(
        prog="warehouse-sim", description="Offline kit readiness planner"
    )
    commands = parser.add_subparsers(dest="operation", required=True)
    commands.add_parser("demo", help="Compare the eight-job plans and single-trip delays")
    commands.add_parser("samples", help="List the bundled fictional scenarios")
    serve = commands.add_parser("serve", help="Start the local planner")
    serve.add_argument("--port", type=int, default=0)
    serve.add_argument(
        "--open", action="store_true", help="Open the planner in the default browser"
    )
    trial = commands.add_parser("trials", help="Compare matched observations in CSV")
    trial.add_argument("csv", type=Path)
    commands.add_parser("template", help="Print the blank trial CSV header").add_argument(
        "--events", action="store_true", help="Use individual work and machine intervals"
    )
    commands.add_parser("replay", help="Recalculate an exported planner study").add_argument(
        "study", type=Path
    )
    for name in ("show", "run", "compare", "stress", "search", "sweep", "audit", "sequence"):
        action = commands.add_parser(name)
        action.add_argument("source", help="Scenario JSON path or bundled sample name")
        if name in ("run", "stress", "search", "sweep", "sequence"):
            action.add_argument("--layout")
        if name in ("run", "stress", "sequence"):
            action.add_argument(
                "--policy",
                default="individual",
                choices=["individual", "cluster", "batch", "protected"],
            )
            action.add_argument("--width", type=int)
            action.add_argument("--protect", type=int)
            action.add_argument("--dispatch", choices=["fifo", "due", "priority"], default="fifo")
            action.add_argument("--route", choices=["simple", "exact", "ortools"], default="simple")
            action.add_argument("--budget-ms", type=int, default=1000)
        if name in ("stress", "search", "run"):
            action.add_argument("--delay", type=int, default=2)
        if name == "run":
            action.add_argument("--trip", type=int)
        if name == "search":
            action.add_argument("--limit", type=int, default=256)
            action.add_argument("--idle-limit", type=int, default=6)
        if name == "sweep":
            action.add_argument("--variable", default="bench_sort_s")
            action.add_argument("--values", type=int, nargs="+", default=list(range(9)))
        if name == "audit":
            action.add_argument("evidence")
    return parser


def _execute(args):
    from .catalog import SAMPLES, sample
    from .demo import demo
    from .engine import run_scenario
    from .evidence import review_handoffs
    from .planning import compare_scenarios, search_groups, sensitivity, stress
    from .trials import analyze_trials

    op = args.operation
    if op == "demo":
        return demo()
    if op == "replay":
        from .study import replay

        return replay(read_json(args.study))
    if op == "samples":
        return {k: sample(k)["name"] for k in SAMPLES}
    if op == "trials":
        with args.csv.open(encoding="utf-8-sig", newline="") as stream:
            return analyze_trials(stream)
    data = sample(args.source) if args.source in SAMPLES else read_json(Path(args.source))
    if op == "show":
        return data
    if op == "audit":
        evidence = (
            sample("handoffs") if args.evidence == "handoffs" else read_json(Path(args.evidence))
        )
        return review_handoffs(data, evidence)
    if op == "compare":
        return compare_scenarios(data)
    if op == "search":
        return search_groups(
            data,
            layout=args.layout,
            delay_s=args.delay,
            idle_limit_s=args.idle_limit,
            limit=args.limit,
        )
    if op == "sweep":
        return sensitivity(data, layout=args.layout, variable=args.variable, values=args.values)
    policy = dict(
        kind=args.policy,
        dispatch=args.dispatch,
        route=args.route,
        budget_ms=args.budget_ms,
    )
    if args.width is not None:
        policy["max_orders"] = args.width
    if args.policy == "protected" and args.protect is not None:
        policy["protect"] = args.protect
    if op == "stress":
        return stress(data, policy, layout=args.layout, delay_s=args.delay)
    if op == "sequence":
        from .optimization import sequence

        return sequence(data, policy, layout=args.layout, budget_ms=args.budget_ms)
    shock = dict(trip=args.trip, delay_s=args.delay) if args.trip is not None else None
    return run_scenario(data, policy, layout=args.layout, disruption=shock)


def main(argv=None):
    args = _arguments().parse_args(argv)
    try:
        if args.operation == "serve":
            from .server import serve

            serve(args.port, args.open)
        elif args.operation == "template":
            from .trials import template

            print(template(args.events), end="")
        else:
            emit(_execute(args))
        return 0
    except (OSError, ValueError, RecursionError, csv.Error) as error:
        print(f"Cannot complete this request. {error}", file=sys.stderr)
        return 2
