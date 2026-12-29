"""Per-kit material availability and lifecycle evidence on the scenario clock."""

from collections import Counter


def watch(pending, jobs, now, ledger):
    """Sample at every release, stock change and departure. No lookahead."""
    if ledger is None:
        return
    for order in pending:
        if order.get("release_s", 0) > now or order.get("cancel_s", float("inf")) <= now:
            continue
        row = jobs[order["id"]]
        if row["material_flow"] is None:
            row["material_flow"] = ledger.release_flow(order)
        short = ledger.plan([order])[1]
        waits = row["stock_waits"]
        waiting = waits and waits[-1]["end_s"] is None
        if short:
            if not waiting:
                waits.append(dict(start_s=now, end_s=None, short=short))
            row["stock_ready_s"] = None
        else:
            if waiting:
                waits[-1]["end_s"] = now
            if row["stock_ready_s"] is None:
                row["stock_ready_s"] = now


def build_history(orders, jobs, trips, explicit_supply):
    """Construct an ordered trace, including zero-duration checks and transitions."""
    for order in orders:
        row = jobs[order["id"]]
        events = row["history"]
        events.clear()

        def add(state, at):
            events.append(dict(state=state, at_s=at))

        release = row["release_s"]
        cancelled = row["state"] == "cancelled"
        if cancelled and order["cancel_s"] <= release:
            add("cancelled", order["cancel_s"])
            row["material_status"] = "cancelled"
            continue
        add("released", release)
        waits = row["stock_waits"]
        for wait in waits:
            if wait["end_s"] is None and cancelled:
                wait["end_s"] = order["cancel_s"]
            if wait["end_s"] != wait["start_s"]:
                add("awaiting_stock", wait["start_s"])
                if (
                    wait["end_s"] is not None
                    and wait["end_s"] != row.get("dispatch_s")
                    and wait["end_s"] != order.get("cancel_s")
                ):
                    add("available", wait["end_s"])
        if explicit_supply and all(w["end_s"] is not None for w in waits):
            row["material_wait_s"] = sum(w["end_s"] - w["start_s"] for w in waits)
        assigned = Counter()
        for lot in row["allocation"] or []:
            assigned[lot["sku"]] += lot["qty"]
        for item in row["material_flow"] or []:
            issued = assigned[item["sku"]]
            item.update(
                allocated=issued,
                checked=issued if row["checked_s"] is not None else 0,
                delivered=issued if row["handoff_s"] is not None else 0,
                usable_at_start=issued if row["start_s"] is not None else None,
            )
        if row["trip"] is not None:
            trip = trips[row["trip"] - 1]
            if explicit_supply:
                add("allocated", row["dispatch_s"])
            add("picking", row["dispatch_s"])
            if trip["mode"] == "batch":
                add("sorting", trip["sort_start_s"])
            add("checking", row["check_start_s"])
            if "failed_s" in row:
                add("correction", row["failed_s"])
                add("rechecking", row["recheck_start_s"])
            if row["checked_s"] is not None:
                add("checked", row["checked_s"])
            if row["handoff_s"] is not None:
                add("handed_off", row["handoff_s"])
                row["material_status"] = "modeled_handoff"
            if row["start_s"] is not None:
                add("processing", row["start_s"])
                add("complete", row["end_s"])
        if cancelled:
            events[:] = [e for e in events if e["at_s"] < order["cancel_s"]]
            add("cancelled", order["cancel_s"])
            row["material_status"] = "reconcile" if row["trip"] else "cancelled"
