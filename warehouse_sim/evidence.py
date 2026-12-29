"""Optional read-only corroboration of reported handoffs, separate from predictions."""

from collections import Counter

from .calendar import FOREVER
from .scenario import DEFAULT_CENTER, validate, versions
from .supply import Ledger
from .validation import array, integer, label, record, require


def _lots(lines):
    counts = Counter()
    for line in array(lines, "confirmed lots", nonempty=True):
        record(line, "confirmed lot", ("sku", "lot", "qty", "source", "revision"))
        pair = (label(line.get("sku"), "sku"), label(line.get("lot"), "lot"))
        counts[pair] += integer(line.get("qty"), "lot quantity", 1)
    return counts


def review_handoffs(scenario, evidence):
    """Confirm material at the intended center only with matching recorded proof.

    A machine's actual availability is intentionally outside this assertion.
    """
    case = validate(scenario)
    record(
        evidence, "evidence", ("schema", "revision", "as_of_s", "confirmations", "source_versions")
    )
    require(evidence.get("schema") == "warehouse.handoffs.v1", "Unknown evidence format")
    require(evidence.get("revision") == case["revision"], "Stale scenario revision")
    require("supply" in case, "Handoff review requires a recorded supply ledger")
    supply = record(case["supply"], "supply")
    cutoff = min(
        integer(evidence.get("as_of_s"), "as_of_s"),
        integer(supply.get("as_of_s", FOREVER), "supply.as_of_s"),
    )
    sources = versions(case, cutoff)
    require(evidence.get("source_versions", {}) == sources, "Stale or missing source version")
    stock = Ledger(dict(supply, as_of_s=cutoff), revision=case["revision"])
    require(
        not any(e["kind"] == "replenish" for e in supply["events"]),
        "Modeled replenishment is not evidence. Supply recorded pick-face releases instead",
    )
    orders = {o["id"]: o for o in case["orders"]}
    results = {
        k: dict(id=k, status="unconfirmed", reason="Missing handoff evidence", delivered_s=None)
        for k in orders
    }
    seen, eligible = {}, []
    for r in array(evidence.get("confirmations"), "confirmations"):
        record(
            r,
            "confirmation",
            (
                "id",
                "order",
                "revision",
                "center",
                "allocated_s",
                "checked_s",
                "delivered_s",
                "known_s",
                "passed",
                "lots",
            ),
        )
        event = label(r.get("id"), "confirmation.id")
        key = label(r.get("order"), "confirmation.order")
        require(key in orders, f"Unknown job {key}")
        for field in ("allocated_s", "checked_s", "delivered_s", "known_s"):
            integer(r.get(field), f"{key}.{field}")
        require(type(r.get("passed")) is bool, "Expected boolean check outcome")
        quantities = _lots(r.get("lots"))
        if r["known_s"] > cutoff:
            continue
        if event in seen:
            require(seen[event] == r, f"Conflicting handoff ID {event}")
            continue
        seen[event] = r
        eligible.append((r, quantities))
    count = Counter(r["order"] for r, _ in eligible)
    for r, quantities in sorted(eligible, key=lambda item: (item[0]["allocated_s"], item[0]["id"])):
        key = r["order"]
        order, result = orders[key], results[key]
        if count[key] != 1:
            result["reason"] = "Multiple handoffs need reconciliation"
        elif r.get("revision") != order.get("revision", case["revision"]):
            result["reason"] = "Order revision mismatch"
        elif any(
            line.get("revision", r["revision"]) != r["revision"]
            or line.get("source", "reserved") != "reserved"
            for line in r["lots"]
        ):
            result["reason"] = "Stale or unreserved lot evidence"
        elif r.get("center") not in [
            order.get("center", DEFAULT_CENTER),
            *order.get("alternates", []),
        ]:
            result["reason"] = "Wrong work center"
        elif not r["passed"]:
            result["reason"] = "Final check failed"
        elif not (
            order.get("release_s", 0)
            <= r["allocated_s"]
            <= r["checked_s"]
            <= r["delivered_s"]
            <= r["known_s"]
            <= cutoff
            and r["delivered_s"] < order.get("cancel_s", FOREVER)
        ):
            result["reason"] = "Sequence or cancellation conflicts with handoff"
        else:
            stock.advance(r["allocated_s"])
            if not stock.issue_reported(order, quantities):
                result["reason"] = "Missing or mismatched cleared reservation"
            else:
                result.update(
                    status="confirmed",
                    reason=None,
                    allocated_s=r["allocated_s"],
                    checked_s=r["checked_s"],
                    delivered_s=r["delivered_s"],
                    center=r["center"],
                    evidence_id=r["id"],
                    lots=[
                        dict(sku=sku, lot=lot, qty=qty)
                        for (sku, lot), qty in sorted(quantities.items())
                    ],
                )
    stock.advance(cutoff)
    return dict(
        basis="reported",
        as_of_s=cutoff,
        revision=case["revision"],
        source_versions=sources,
        confirmed=[k for k, v in results.items() if v["status"] == "confirmed"],
        jobs=list(results.values()),
        stock=stock.report(),
    )
