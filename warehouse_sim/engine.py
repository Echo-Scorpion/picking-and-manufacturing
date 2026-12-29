"""Deterministic dispatch and service on a shared scenario clock.

Independent pickers reserve inventory at departure. A downstream sorter never
delays a picker's next departure. Production consumes only checked handoffs.
"""

from dataclasses import asdict

from .calendar import FOREVER, overlap, staffed, windows, work
from .history import build_history, watch
from .packet import costs
from .policies import formation, policy_for, rank
from .production import production
from .routing import Layout
from .scenario import fits, load_size, validate, versions
from .supply import Ledger
from .validation import integer, record, require, require_feasible


class Worker:
    def __init__(self, name, schedule):
        self.name = name
        self.schedule = schedule
        self.at = 0
        self.busy = 0

    def resume_for(self, kind):
        instant = staffed(self.schedule, self.at)
        require_feasible(
            instant is not None, f"{self.name} needs another staffed window for {kind}"
        )
        self.at = instant

    def perform(self, trip, kind, duration, job=None):
        if duration == 0 and kind in ("pick", "check", "recheck"):
            self.resume_for(kind)
        spans = work(self.schedule, self.at, duration)
        require_feasible(spans is not None, f"{self.name} needs another staffed window for {kind}")
        for start, end in spans:
            trip["segments"].append(
                dict(kind=kind, resource=self.name, start_s=start, end_s=end, job=job)
            )
            self.at = end
        self.busy += duration
        return spans[0][0] if spans else self.at


def _complete(trip, worker, orders, jobs, data, layout, policy):
    work_cost = trip["costs"]
    worker.at = max(worker.at, trip["returned_s"])
    trip["sort_start_s"] = worker.perform(trip, "sort", work_cost["sort_s"])
    trip["bench_start_s"] = trip["sort_start_s"]
    for order in orders:
        key = order["id"]
        row = jobs[key]
        row["check_start_s"] = worker.perform(trip, "check", data["rates"]["check_s"], key)
        if key == trip["orders"][0] and not work_cost["sort_s"]:
            trip["bench_start_s"] = row["check_start_s"]
        recover = set(order.get("repick", [])) | set(trip["relocated"].get(key, []))
        if "correction_s" in order or recover:
            row["failed_s"] = worker.at
            worker.perform(trip, "correction", order.get("correction_s", 0), key)
            if recover:
                # Collect the missing, already claimed units. Never issue the lot twice.
                missing = [line for line in order["lines"] if line["sku"] in recover]
                # The slot may change between a failed check and the next shift.
                worker.resume_for("repick")
                route = layout.route([dict(id=key, lines=missing)], policy, worker.at)
                correction = dict(
                    job=key, mode="individual", route=route, start_s=worker.at, segments=[]
                )
                _collect(correction, worker, data, layout)
                require_feasible(
                    not correction["relocated"], f"Slot changed again during {key} repick. Replan"
                )
                correction["end_s"] = worker.at
                for segment in correction["segments"]:
                    segment.update(job=key, kind="repick_" + segment["kind"])
                trip["segments"].extend(correction["segments"])
                trip["corrections"].append(correction)
            row["recheck_start_s"] = worker.perform(trip, "recheck", data["rates"]["check_s"], key)
        checked = worker.at
        if checked < order.get("cancel_s", FOREVER):
            row["checked_s"] = checked
        worker.perform(trip, "delivery", data.get("delivery_s", 0), key)
        if order.get("cancel_s", FOREVER) <= worker.at:
            row.update(state="cancelled", reason="Cancelled in transit. Reconcile issued stock.")
            continue
        row.update(
            state="handed_off",
            handoff_s=worker.at,
            late=worker.at > row["due_s"],
            tardiness_s=max(0, worker.at - row["due_s"]),
        )
    trip["end_s"] = worker.at


def _new_rows(orders):
    return {
        o["id"]: dict(
            id=o["id"],
            due_s=o["due_s"],
            release_s=o.get("release_s", 0),
            priority=o.get("priority", 0),
            state="pending",
            trip=None,
            checked_s=None,
            handoff_s=None,
            late=None,
            reason=None,
            start_s=None,
            end_s=None,
            starved_s=None,
            queue_s=None,
            supply_status="assumed",
            allocation=None,
            history=[],
            stock_waits=[],
            stock_ready_s=None,
            material_wait_s=None,
            material_flow=None,
            material_status="unavailable",
        )
        for o in orders
    }


def _trip_group(pending, now, p, served, rates, cart, worker, pickers, stock):
    released = [
        o
        for o in pending
        if o.get("release_s", 0) <= now and (stock is None or not stock.plan([o])[1])
    ]
    if p.reserve_rush and worker is pickers[-1]:
        released = [o for o in released if o.get("priority", 0)]
    if not released:
        return [], None
    ordered = sorted(released, key=lambda o: rank(o, p.dispatch))
    if p.kind == "groups":
        ordered = pending
    mode, width = formation(p, ordered[0], served, len(pending), rates["totes"])
    group = []
    for order in ordered[:width]:
        if order.get("release_s", 0) > now or not fits([*group, order], cart):
            break
        if stock and stock.plan([*group, order])[1]:
            break
        group.append(order)
    if p.kind == "groups" and len(group) != width:
        return [], None
    return group, mode


def _collect(trip, worker, data, layout):
    rates = data["rates"]

    def handle(count, location):
        if not count:
            return
        worker.perform(trip, "pick", count * rates["pick_s"])
        if layout.storage.moves:
            at = layout.storage.at(worker.at)
            for item in route["pickups"]:
                if item["location"] == location and at[item["sku"]] != location:
                    items = trip["relocated"].setdefault(item["job"], [])
                    if item["sku"] not in items:
                        items.append(item["sku"])
        if trip["mode"] == "cluster":
            worker.perform(trip, "place", count * rates["tote_drop_s"])

    route = trip["route"]
    trip["relocated"] = {}
    handle(route["origin_picks"], route["path"][0])
    for leg in route["legs"]:
        duration = leg["metres"] * rates["seconds_per_m"]
        if data.get("exclusive_aisles"):
            start = layout.reserve_edge(worker, leg, duration)
            worker.perform(trip, "blocked", overlap(worker.schedule, worker.at, start))
            worker.at = start
        leg["depart_s"] = worker.at
        worker.perform(trip, "travel", duration)
        leg["arrive_s"] = worker.at
        handle(leg["picks"], leg["target"])


def _dispatch(data, p, layout, jobs, disruption, stock):
    rates, cart = data["rates"], data.get("cart", {})
    pending = data["orders"].copy()
    for order in pending:
        require(fits([order], cart), f"Order {order['id']} cannot fit a safe cart")
    pickers = [
        Worker(f"Picker {i + 1}", windows(data.get("picker_windows")))
        for i in range(data.get("pickers", 1))
    ]
    sorters = [
        Worker(f"Bench {i + 1}", windows(data.get("sorter_windows")))
        for i in range(data.get("sorters", 0))
    ]
    require(
        not p.reserve_rush or len(pickers) > 1, "Reserve a rush picker only with multiple pickers"
    )
    require(
        p.kind != "groups" or not any("cancel_s" in o for o in pending),
        "Fixed groups cannot contain cancellations",
    )
    queue, trips = [], []
    now = 0
    while pending:
        if stock:
            stock.advance(now)
        for order in pending.copy():
            if order.get("cancel_s", FOREVER) <= now:
                pending.remove(order)
                jobs[order["id"]].update(state="cancelled", reason="Cancelled before dispatch")
        if not pending:
            break
        watch(pending, jobs, now, stock)
        dispatched = False
        for worker in pickers:
            if staffed(worker.schedule, max(now, worker.at)) != now or not pending:
                continue
            group, mode = _trip_group(
                pending, now, p, len(trips), rates, cart, worker, pickers, stock
            )
            if not group:
                continue
            route = layout.route(group, p, now)
            load = load_size(group)
            price = costs(rates, mode, route["walk_m"], load["max_picks"], len(group))
            number = len(trips) + 1
            trip = dict(
                trip=number,
                mode=mode,
                worker=worker.name,
                orders=[o["id"] for o in group],
                start_s=now,
                costs=asdict(price),
                route=route,
                load=load,
                segments=[],
                corrections=[],
            )
            claims = stock.allocate(group) if stock else {}
            for order in group:
                pending.remove(order)
                jobs[order["id"]].update(trip=number, dispatch_s=now)
                if stock:
                    jobs[order["id"]].update(
                        supply_status="allocated", allocation=claims[order["id"]]
                    )
            worker.at = now
            _collect(trip, worker, data, layout)
            if number == disruption.get("trip"):
                worker.perform(trip, "disruption", disruption["delay_s"])
            trip["returned_s"] = worker.at
            trips.append(trip)
            if sorters:
                queue.append((trip, group))
            else:
                _complete(trip, worker, group, jobs, data, layout, p)
            dispatched = True
        if not dispatched:
            future = [
                time
                for worker in pickers
                if (time := staffed(worker.schedule, max(worker.at, now))) is not None
                and time > now
            ]
            future.extend(
                t
                for o in pending
                for t in (o.get("release_s"), o.get("cancel_s"))
                if t is not None and t > now
            )
            if stock and stock.next_event is not None:
                future.append(stock.next_event)
            if not future and stock:
                for order in pending:
                    _, short = stock.plan([order])
                    jobs[order["id"]].update(
                        state="awaiting_stock" if short else "blocked",
                        reason="Insufficient released stock"
                        if short
                        else "Waiting for group or staffed picker",
                        supply_status="unallocated",
                        short=short,
                    )
                break
            require_feasible(
                future, "No feasible dispatch. Check picker windows and fixed group capacity"
            )
            now = min(future)
    for trip, group in sorted(queue, key=lambda pair: pair[0]["returned_s"]):
        sorter = min(sorters, key=lambda w: w.at)
        _complete(trip, sorter, group, jobs, data, layout, p)
    require(not disruption or disruption["trip"] <= len(trips), "Disruption targets a missing trip")
    return trips, pickers, sorters


def run_scenario(scenario, policy="individual", *, layout=None, disruption=None):
    """Replay a scenario without mutating inputs. Times are modeled integer seconds."""
    data = validate(scenario)
    if disruption is None:
        disruption = {}
    else:
        record(disruption, "disruption", ("trip", "delay_s"))
        integer(disruption.get("trip"), "disruption.trip", 1)
        integer(disruption.get("delay_s"), "disruption.delay_s")
    if layout is None:
        layout = next(iter(data["layouts"]))
    require(layout in data["layouts"], f"Unknown layout {layout}")
    orders = data["orders"]
    p = policy_for(policy, len(orders), data["rates"]["totes"])
    area = Layout(data["layouts"][layout], orders, data.get("exclusive_aisles", False))
    jobs = _new_rows(orders)
    stock = Ledger(data["supply"], revision=data["revision"]) if "supply" in data else None
    trips, pickers, sorters = _dispatch(data, p, area, jobs, disruption, stock)
    cutoff = max((t["end_s"] for t in trips), default=0)
    storage = area.storage.report(cutoff)
    if stock:
        stock.advance(cutoff)
    refill = stock.labor if stock else 0
    schedule = production(orders, jobs, data.get("centers", {}))
    build_history(orders, jobs, trips, stock is not None)
    for trip in trips:
        trip["walk_m"] = trip["route"]["walk_m"] + sum(
            c["route"]["walk_m"] for c in trip["corrections"]
        )
    rows = list(jobs.values())
    required = [r for r in rows if r["state"] != "cancelled"]
    finish = [r["handoff_s"] for r in required]
    complete = None not in finish
    picker = sum(w.busy for w in pickers)
    bench = sum(w.busy for w in sorters)
    labor = picker + bench + storage["labor_s"] + refill
    finished = complete and not schedule["unscheduled"]
    late = [r["id"] for r in rows if r["late"]]
    return dict(
        schema="warehouse.result.v1",
        basis="modeled",
        revision=data["revision"],
        source_versions=versions(data),
        status="simulated" if finished else "incomplete",
        layout=layout,
        locations=area.locations,
        policy=p.settings(),
        disruption=disruption,
        trips=trips,
        jobs=rows,
        late=late,
        urgent_late=[r["id"] for r in rows if r["priority"] and r["late"]],
        walk_m=sum(t["walk_m"] for t in trips),
        labor_s=labor,
        correct_per_labor_hour=(
            round(len(required) * 3600 / labor, 3) if labor and required and finished else None
        ),
        bench_wait_s=sum(t["bench_start_s"] - t["returned_s"] for t in trips) if sorters else 0,
        storage=storage,
        stock=stock.report() if stock else None,
        replenishment_labor_s=refill,
        blocked_s=sum(
            s["end_s"] - s["start_s"]
            for t in trips
            for s in t["segments"]
            if s["kind"] in ("blocked", "repick_blocked")
        ),
        picker_labor_s=picker,
        bench_labor_s=bench,
        move_labor_s=storage["labor_s"],
        elapsed_s=max(finish, default=0) if complete else None,
        finish_s=finish,
        **schedule,
    )
