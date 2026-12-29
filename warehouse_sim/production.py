"""Replay verified kits through non-overlapping work centers and dependencies."""

from .calendar import center_calendar, work
from .scenario import DEFAULT_CENTER
from .validation import require


def _plan_job(order, row, when, schedule, center, finished):
    """Return a feasible placement and the material-only portion of idle time."""
    needs = order.get("requires", [])
    if row["handoff_s"] is None or not all(n in finished for n in needs):
        return None
    gate = max(when, order.get("release_s", 0), *(finished[n] for n in needs))
    duration = order.get("setup_s", 0) + order.get("process_s", center["cycle_s"])
    continuous = center.get("continuous", False)
    earliest = work(schedule, gate, duration, continuous=continuous)
    if not earliest:
        return None
    ready = earliest[0][0]
    spans = work(schedule, max(ready, row["handoff_s"]), duration, continuous=continuous)
    if not spans:
        return None
    return ready, spans


def production(orders, jobs, centers):
    empty = dict(
        starvation_s=None,
        queue_mean_s=None,
        production_end_s=None,
        production=[],
        unscheduled=[],
        staffed_idle={},
        unavailable_s={},
        center_windows={},
    )
    if not centers:
        return dict(empty, schedule_status="unknown")
    calendars = {k: center_calendar(v) for k, v in centers.items()}
    resources = {k: spans for k, (spans, _) in calendars.items()}
    free = {k: v.get("opens_s", 0) for k, v in centers.items()}
    idle = dict.fromkeys(centers, 0)
    pending = {o["id"]: o for o in orders if jobs[o["id"]]["state"] != "cancelled"}
    finished, rows = {}, []
    while pending:
        proposals = []
        for name, station in centers.items():
            sequence = station.get("sequence", "fixed")
            candidates = [
                o
                for o in pending.values()
                if name in [o.get("center", DEFAULT_CENTER), *o.get("alternates", [])]
            ]
            if sequence == "fixed":
                candidates = candidates[:1]
            for index, order in enumerate(candidates):
                key = order["id"]
                plan = _plan_job(order, jobs[key], free[name], resources[name], station, finished)
                if plan:
                    ready, spans = plan
                    priority = -order.get("priority", 0) if sequence == "priority" else 0
                    proposals.append((spans[0][0], priority, index, name, key, ready, spans))
        if not proposals:
            break
        start, _, _, name, key, ready, spans = min(proposals)
        order = pending.pop(key)
        handoff = jobs[key]["handoff_s"]
        end = spans[-1][1]
        # Calendar closure, precedence and setup must not inflate material losses.
        gaps = [
            [max(a, ready), min(b, handoff)]
            for a, b in resources[name]
            if min(b, handoff) > max(a, ready)
        ]
        lost = sum(b - a for a, b in gaps)
        require(end > start and start >= free[name], "Invalid station occupancy")
        idle[name] += lost
        free[name] = finished[key] = end
        jobs[key].update(
            state="complete",
            start_s=start,
            end_s=end,
            machine_ready_s=ready,
            center=name,
            starved_s=lost,
            queue_s=start - handoff,
        )
        rows.append(
            dict(
                id=key,
                center=name,
                start_s=start,
                end_s=end,
                spans=[list(span) for span in spans],
                gaps=gaps,
                setup_s=order.get("setup_s", 0),
            )
        )
    status = "incomplete" if pending else "complete"
    unavailable = {}
    for key, (_, breaks) in calendars.items():
        stops = unavailable[key] = {}
        for a, b, kind in breaks:
            duration = max(0, min(b, free[key]) - max(a, centers[key].get("opens_s", 0)))
            if duration:
                stops[kind] = stops.get(kind, 0) + duration
    for key in pending:
        row = jobs[key]
        if row["handoff_s"] is not None:
            row["reason"] = "No feasible station window or waiting for a predecessor"
    return dict(
        schedule_status=status,
        production=rows,
        unscheduled=list(pending),
        staffed_idle=idle,
        unavailable_s=unavailable,
        center_windows={k: [list(span) for span in v] for k, v in resources.items()},
        starvation_s=None if pending else sum(idle.values()),
        queue_mean_s=(
            None if pending or not rows else sum(jobs[r["id"]]["queue_s"] for r in rows) / len(rows)
        ),
        production_end_s=None if pending else max(finished.values(), default=0),
    )
