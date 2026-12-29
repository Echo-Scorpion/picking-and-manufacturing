"""Independent CSV input for paired observations. No connection to the simulator."""

import csv
from statistics import mean, median, stdev
from .observations import EVENT_HEADER, summarize

from .validation import choice, label, require

HEADER = (
    "block,method,sequence,workload,kits,first_checked_s,last_checked_s,elapsed_s,"
    "pick_labor_s,sort_labor_s,other_labor_s,walk_m,late,urgent_late,starvation_s,"
    "mispicks,corrections"
)


def template(events=False):
    return (EVENT_HEADER if events else HEADER) + "\n"


def _values(row, line):
    require(None not in row and None not in row.values(), f"Line {line} has the wrong width")
    for key, value in row.items():
        if key not in ("method", "block", "workload"):
            require(
                value.isascii() and value.isdigit() and len(value) <= 12,
                f"Line {line} needs a nonnegative whole number for {key}",
            )
            row[key] = int(value)
    choice(row["method"], ("current", "candidate"), f"Line {line} method")
    label(row["workload"], "workload")
    label(row["block"], "block")
    require(row["sequence"] in (1, 2), f"Line {line} needs sequence 1 or 2")
    require(
        0 < row["kits"] and row["urgent_late"] <= row["late"] <= row["kits"],
        f"Line {line} has inconsistent kit counts",
    )
    require(row["corrections"] >= row["mispicks"], f"Line {line} has unresolved errors")
    require(
        row["first_checked_s"] <= row["last_checked_s"] <= row["elapsed_s"],
        f"Line {line} excludes a check or has invalid times",
    )
    row["labor_s"] = sum(row[k] for k in ("pick_labor_s", "sort_labor_s", "other_labor_s"))
    require(row["labor_s"] > 0, f"Line {line} needs positive labor through the last check")
    row["correct_per_labor_hour"] = round(row["kits"] * 3600 / row["labor_s"], 3)
    return row


def analyze_trials(stream):
    """Use an open text stream. Require complete workload-matched trial blocks."""
    reader = csv.DictReader(stream, strict=True)
    if reader.fieldnames == EVENT_HEADER.split(","):
        inputs, timings = summarize(reader)
    else:
        require(reader.fieldnames == HEADER.split(","), "Use the original trial template header")
        inputs, timings = reader, []
    pairs = {}
    for raw in inputs:
        row = _values(raw, reader.line_num)
        pair = pairs.setdefault(row["block"], {})
        require(row["method"] not in pair, f"Repeated method in block {row['block']}")
        pair[row["method"]] = row
    require(pairs, "No observed blocks supplied")
    blocks = []
    fields = (
        "labor_s",
        "elapsed_s",
        "walk_m",
        "late",
        "urgent_late",
        "starvation_s",
        "mispicks",
        "corrections",
        "correct_per_labor_hour",
    )
    for key, pair in pairs.items():
        require(len(pair) == 2, f"Missing paired trial in block {key}")
        a, b = pair["current"], pair["candidate"]
        require(all(a[k] == b[k] for k in ("workload", "kits")), f"Workload mismatch in {key}")
        require(a["sequence"] != b["sequence"], f"Unknown trial order in {key}")
        blocks.append(dict(id=key, **pair, delta={k: round(b[k] - a[k], 3) for k in fields}))
    stats = {}
    for key in fields:
        values = [row["delta"][key] for row in blocks]
        stats[key] = dict(
            mean=mean(values),
            median=median(values),
            minimum=min(values),
            maximum=max(values),
            stdev=stdev(values) if len(values) > 1 else None,
        )
    first = sum(row["current"]["sequence"] == 1 for row in blocks)
    return dict(
        basis="reported",
        paired_blocks=len(blocks),
        blocks=blocks,
        timings=timings,
        paired_deltas=stats,
        order_balance=dict(current_first=first, candidate_first=len(blocks) - first),
    )
