"""Optional independent queue check and bounded manufacturing sequence advice."""

from copy import deepcopy

from .calendar import center_calendar
from .engine import run_scenario
from .history import build_history
from .solver_budget import DISABLED
from .production import production
from .scenario import DEFAULT_CENTER
from .validation import integer, require


def replay_queue(run, *, opens_s, cycle_s):
    """Independently replay the simple fixed-sequence, single-center benchmark."""
    import simpy

    require(run["status"] == "simulated" and run["finish_s"], "Supply a complete replay")
    integer(opens_s, "opens_s")
    integer(cycle_s, "cycle_s", 1)
    env = simpy.Environment()
    arrivals = [env.timeout(t) for t in run["finish_s"]]
    idle, queue = [], []

    def cell():
        yield env.timeout(opens_s)
        for event, handoff in zip(arrivals, run["finish_s"]):
            available = env.now
            yield event
            idle.append(env.now - available)
            queue.append(env.now - handoff)
            yield env.timeout(cycle_s)

    env.process(cell())
    env.run()
    return dict(
        basis="modeled",
        starvation_s=sum(idle),
        queue_mean_s=sum(queue) / len(queue),
        production_end_s=env.now,
    )


def sequence(scenario, policy="individual", *, layout=None, budget_ms=1000, disruption=None):
    """Try a non-preemptive schedule. Keep a feasible reference on any solver limit."""
    integer(budget_ms, "budget_ms", 1, 5000)
    baseline = run_scenario(scenario, policy, layout=layout, disruption=disruption)
    require(
        baseline["schedule_status"] == "complete"
        and baseline["production"]
        and len(baseline["production"]) == len(scenario["orders"]),
        "Sequence advice requires complete picked jobs and a feasible reference schedule",
    )

    def fallback(reason):
        return dict(
            basis="modeled",
            method="fallback",
            status=reason,
            budget_ms=budget_ms,
            baseline_end_s=baseline["production_end_s"],
            plan=baseline,
        )

    if reason := DISABLED.get():
        return fallback(reason)
    try:
        from ortools.sat.python import cp_model
    except (ImportError, OSError):
        return fallback("OR-Tools unavailable")
    orders = deepcopy(scenario["orders"])
    centers = deepcopy(scenario["centers"])
    if len(orders) > 200:
        return fallback("More than 200 jobs")
    horizon = baseline["production_end_s"]
    if horizon >= 2**45:
        return fallback("Outside the bounded scheduling horizon")
    jobs = {row["id"]: deepcopy(row) for row in baseline["jobs"]}
    model = cp_model.CpModel()
    starts, ends, options = {}, {}, {}
    intervals = {k: [] for k in centers}
    for order in orders:
        key = order["id"]
        begin = starts[key] = model.new_int_var(jobs[key]["handoff_s"], horizon, f"start_{key}")
        end = ends[key] = model.new_int_var(0, horizon, f"end_{key}")
        choices = options[key] = []
        for name in dict.fromkeys(
            [order.get("center", DEFAULT_CENTER), *order.get("alternates", [])]
        ):
            cell = centers[name]
            duration = order.get("process_s", cell["cycle_s"]) + order.get("setup_s", 0)
            for n, (a, b) in enumerate(center_calendar(cell)[0]):
                first, last = max(a, cell.get("opens_s", 0)), min(b, horizon)
                if first + duration > last:
                    continue
                used = model.new_bool_var(f"use_{key}_{name}_{n}")
                model.add(begin >= first).only_enforce_if(used)
                model.add(end <= last).only_enforce_if(used)
                intervals[name].append(
                    model.new_optional_interval_var(
                        begin, duration, end, used, f"task_{key}_{name}_{n}"
                    )
                )
                choices.append((name, used))
        if not choices:
            return fallback("No continuous interval within the reference horizon")
        model.add_exactly_one([v for _, v in choices])
    for order in orders:
        for dependency in order.get("requires", []):
            model.add(starts[order["id"]] >= ends[dependency])
    for tasks in intervals.values():
        model.add_no_overlap(tasks)
    last = model.new_int_var(0, horizon, "last_finish")
    model.add_max_equality(last, list(ends.values()))
    model.minimize(last)
    solver = cp_model.CpSolver()
    solver.parameters.num_search_workers = 1
    solver.parameters.max_time_in_seconds = budget_ms / 1000
    status = solver.solve(model)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return fallback(f"No accepted solution ({solver.status_name(status)})")
    # Independently replay the chosen order against the exact same checked handoffs.
    for cell in centers.values():
        cell.update(sequence="fixed", continuous=True)
    orders.sort(key=lambda o: solver.value(starts[o["id"]]))
    for order in orders:
        group = options[order["id"]]
        order.update(center=next(name for name, used in group if solver.value(used)), alternates=[])
    schedule = production(orders, jobs, centers)
    if schedule["unscheduled"] or schedule["production_end_s"] > horizon:
        return fallback("Independent replay rejected the proposed sequence")
    plan = dict(baseline, **schedule)
    build_history(orders, jobs, plan["trips"], "supply" in scenario)
    plan["jobs"] = list(jobs.values())
    return dict(
        basis="modeled",
        method="CP-SAT",
        status=solver.status_name(status),
        budget_ms=budget_ms,
        baseline_end_s=horizon,
        plan=plan,
    )
