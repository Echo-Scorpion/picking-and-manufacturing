"""Counterfactual comparisons, disruption tests and bounded release planning."""

from copy import deepcopy
from hashlib import sha256
import json

from .engine import run_scenario
from .packet import METHODS
from .scenario import fits, from_packet, validate
from .validation import InfeasiblePlan, array, integer, require


def fingerprint(data):
    encoded = json.dumps(
        data, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":")
    ).encode()
    return sha256(encoded).hexdigest()


def compare_scenarios(
    demand, baseline=None, candidate=None, policies=None, schedule=None, disruptions=None
):
    """Compare the same demand on one or two named or inline layouts."""
    data = deepcopy(demand) if "schema" in demand else from_packet(demand)
    if schedule is not None:
        data["centers"] = deepcopy(schedule)
    data = validate(data)
    layouts = []
    for name, raw in (("Baseline", baseline), ("Candidate", candidate)):
        if raw is None:
            continue
        if isinstance(raw, dict):
            require(name not in data["layouts"], f"Layout name {name} is already in use")
            data["layouts"][name] = raw
            raw = name
        require(isinstance(raw, str) and raw in data["layouts"], f"Unknown layout {raw}")
        layouts.append(raw)
    if not layouts:
        layouts = list(data["layouts"])
    choices = METHODS if policies is None else policies
    shocks = [None] if disruptions is None else array(disruptions, "disruptions", nonempty=True)
    require(isinstance(choices, (list, tuple)) and choices, "Give at least one policy")
    runs = [
        run_scenario(data, policy, layout=name, disruption=delay)
        for name in layouts
        for policy in choices
        for delay in shocks
    ]
    return dict(
        schema="warehouse.comparison.v1",
        basis="modeled",
        revision=data["revision"],
        snapshot=fingerprint(data),
        runs=runs,
    )


def stress(scenario, policy, *, layout=None, delay_s=2):
    """Place a single disruption independently on every dispatched trip."""
    integer(delay_s, "delay_s")
    initial = run_scenario(scenario, policy, layout=layout)
    rows = []
    for number in range(len(initial["trips"]) + 1):
        run = (
            initial
            if number == 0
            else run_scenario(
                scenario, policy, layout=layout, disruption=dict(trip=number, delay_s=delay_s)
            )
        )
        rows.append(
            dict(
                trip=number,
                status=run["status"],
                labor_s=run["labor_s"],
                late=run["late"],
                starvation_s=run["starvation_s"],
                production_end_s=run["production_end_s"],
            )
        )
    complete = all(r["status"] == "simulated" and r["starvation_s"] is not None for r in rows)
    return dict(
        basis="modeled",
        delay_s=delay_s,
        cases=rows,
        complete=complete,
        worst_labor_s=max(r["labor_s"] for r in rows),
        worst_starvation_s=max(r["starvation_s"] for r in rows) if complete else None,
        max_late=max(len(r["late"]) for r in rows),
        walk_m=initial["walk_m"],
    )


def _groups(remaining, capacity, prefix=()):
    if not remaining:
        yield prefix
    for width in range(1, min(remaining, capacity) + 1):
        yield from _groups(remaining - width, capacity, (*prefix, width))


def search_groups(scenario, *, layout=None, delay_s=2, idle_limit_s=6, limit=256):
    """Screen safe consecutive groups. Return a decision only for a complete replay."""
    data = validate(scenario)
    orders = data["orders"]
    integer(limit, "limit", 1, 4096)
    integer(idle_limit_s, "idle_limit_s")
    integer(delay_s, "delay_s")
    require(len(orders) <= 20, "Use a window of up to 20 orders for grouping search")
    require(data.get("centers"), "A machine schedule is required to screen starvation")
    require(not any("cancel_s" in o for o in orders), "Exclude cancelled jobs before group search")
    require(data.get("pickers", 1) == 1, "Group search currently dispatches one picker")
    best, rejected = None, []
    evaluated = on_time = delay_cases = qualified = 0
    exhaustive = True
    for widths in _groups(len(orders), data["rates"]["totes"]):
        if evaluated == limit:
            exhaustive = False
            break
        evaluated += 1
        start, valid = 0, True
        for n in widths:
            valid &= fits(orders[start : start + n], data.get("cart", {}))
            start += n
        if not valid:
            rejected.append("Capacity")
            continue
        try:
            report = stress(
                data, dict(kind="groups", groups=list(widths)), layout=layout, delay_s=delay_s
            )
        except InfeasiblePlan as error:
            rejected.append(str(error))
            continue
        nominal = report["cases"][0]
        delay_cases += len(report["cases"]) - 1
        if nominal["status"] == "simulated" and not nominal["late"]:
            on_time += 1
        if not report["complete"]:
            rejected.append("Incomplete supply or schedule")
            continue
        if report["max_late"] or report["worst_starvation_s"] > idle_limit_s:
            continue
        qualified += 1
        score = report["worst_labor_s"], report["worst_starvation_s"], report["walk_m"], widths
        if best is None or score < best[0]:
            best = score, dict(groups=list(widths), **report)
    return dict(
        basis="modeled",
        exhaustive=exhaustive,
        evaluated=evaluated,
        on_time=on_time,
        qualified=qualified,
        delay_cases=delay_cases,
        idle_limit_s=idle_limit_s,
        rejected=len(rejected),
        reasons=sorted(set(rejected)),
        best=best[1] if best else None,
    )


def sensitivity(scenario, *, layout=None, variable="bench_sort_s", values=range(9)):
    """Change one factor, preserve every deadline and rerun every reference policy."""
    require(variable in ("bench_sort_s", "tote_drop_s", "cycle_s"), "Unsupported sweep")
    data = validate(scenario)
    rows = []
    for value in values:
        integer(value, variable, int(variable == "cycle_s"))
        if variable == "cycle_s":
            require(len(data.get("centers", {})) == 1, "Cycle sweep requires exactly one center")
            next(iter(data["centers"].values()))["cycle_s"] = value
        else:
            data["rates"][variable] = value
        runs = {k: run_scenario(data, k, layout=layout) for k in METHODS}
        leaders = {}
        for metric in ("labor_s", "starvation_s"):
            measured = {
                k: r[metric]
                for k, r in runs.items()
                if r["status"] == "simulated" and r[metric] is not None
            }
            leaders[metric] = (
                [k for k, v in measured.items() if v == min(measured.values())]
                if measured
                else None
            )
        rows.append(
            dict(
                value=value,
                leaders=leaders,
                methods={
                    k: {
                        f: r[f]
                        for f in (
                            "labor_s",
                            "starvation_s",
                            "late",
                            "status",
                            "walk_m",
                            "production_end_s",
                            "queue_mean_s",
                            "elapsed_s",
                            "urgent_late",
                        )
                    }
                    for k, r in runs.items()
                },
            )
        )
    require(rows, "Select at least one sensitivity value")
    return dict(basis="modeled", variable=variable, rows=rows)
