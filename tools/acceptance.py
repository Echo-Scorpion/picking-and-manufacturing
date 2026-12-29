"""Auditable local acceptance, separate from the six unchanged reference packet answers."""

import json
from copy import deepcopy
from itertools import product

from warehouse_sim import (
    Cluster,
    InputError,
    ProtectEarlyOrders,
    compare_scenarios,
    review_handoffs,
    run_scenario,
    search_groups,
    sensitivity,
)
from warehouse_sim.catalog import sample
from warehouse_sim.demo import demo


def audit_cases():
    case = sample("stock")
    proof = sample("handoffs")
    positive = review_handoffs(case, proof)
    assert positive["confirmed"] == ["K"]
    assert positive["jobs"][0]["delivered_s"] == 330
    cases = []

    def add(name, edit):
        data, evidence = deepcopy(case), deepcopy(proof)
        edit(data, evidence, evidence["confirmations"][0])
        cases.append((name, data, evidence))

    for key, value in (
        ("passed", False),
        ("revision", "old"),
        ("center", "Elsewhere"),
        ("known_s", 401),
        ("known_s", 329),
        ("checked_s", 331),
        ("delivered_s", 327),
        ("allocated_s", 299),
        ("allocated_s", 329),
    ):
        add(key + "=" + str(value), lambda d, e, c: c.update({key: value}))
    for key, value in (
        ("sku", "Other"),
        ("qty", 15),
        ("qty", 17),
        ("lot", "Old"),
        ("source", "free"),
        ("revision", "old"),
    ):
        add("lot " + key + "=" + str(value), lambda d, e, c: c["lots"][0].update({key: value}))
    add("stale snapshot", lambda d, e, c: e.update(revision="old"))
    add("wrong job", lambda d, e, c: c.update(order="J88"))
    add("missing delivery", lambda d, e, c: e.update(confirmations=[]))
    add("multiple deliveries", lambda d, e, c: e["confirmations"].append(dict(c, id="Other")))
    add("ambiguous identity", lambda d, e, c: e["confirmations"].append(dict(c, passed=False)))
    add("canceled", lambda d, e, c: d["orders"][0].update(cancel_s=330))
    add("missing allocation", lambda d, e, c: d["supply"]["events"].pop())
    add("competing job", lambda d, e, c: d["supply"]["events"][-1].update(owner="Other"))
    add("stale allocation", lambda d, e, c: d["supply"]["events"][-1].update(revision="0"))
    add("late clearance report", lambda d, e, c: d["supply"]["events"][-2].update(known_s=332))
    add("promise only", lambda d, e, c: d["supply"]["events"][0].update(kind="promise"))
    add("arrival only", lambda d, e, c: d["supply"]["events"][0].update(kind="arrival"))
    add("calendar cutoff", lambda d, e, c: d["supply"].update(inspection_windows=[[0, 300]]))
    add("old evidence", lambda d, e, c: e.update(as_of_s=330))
    add("old stock snapshot", lambda d, e, c: d["supply"].update(as_of_s=299))
    add("pack size unknown", lambda d, e, c: d["supply"].update(pack_sizes={}))
    add("held stock", lambda d, e, c: d["supply"]["events"].pop(-2))
    add(
        "missing source version",
        lambda d, e, c: d.update(
            source_versions={"calendar": {"revision": "holiday-1", "known_s": 10}}
        ),
    )
    add(
        "future calendar",
        lambda d, e, c: d.update(
            source_versions={"calendar": {"revision": "holiday-2", "known_s": 401}}
        ),
    )
    add(
        "wrong conversion snapshot",
        lambda d, e, c: e.update(source_versions={"quantities": "other"}),
    )

    def before_receipt(data, evidence, confirmation):
        events = data["supply"]["events"]
        events[0]["at_s"] = 240
        events[1]["known_s"] = events[2]["known_s"] = 250

    def replaced_claim(data, evidence, confirmation, replacement_at=310):
        events = data["supply"]["events"]
        events.extend(
            [
                dict(events[-1], id="lost", kind="release", at_s=302, known_s=350),
                dict(events[0], id="new", at_s=replacement_at),
                dict(events[1], id="fresh", at_s=replacement_at),
                dict(events[-1], id="again", at_s=replacement_at),
            ]
        )
        confirmation["allocated_s"] = 305

    def split_lots(data, evidence, confirmation, pieces=8):
        events = data["supply"]["events"]
        for event in (events[0], events[1], events[-1]):
            events.append(dict(event, id=event["id"] + "-B", lot="B", unit="each", qty=8))
        confirmation["lots"] = [
            dict(sku="Clip", lot="A", qty=16 - pieces),
            dict(sku="Clip", lot="B", qty=pieces),
        ]

    add("clearance before physical receipt", before_receipt)
    add("later reservation conceals release", replaced_claim)
    add("overdrawn split lot", lambda d, e, c: split_lots(d, e, c, 9))
    split_case, split_proof = deepcopy(case), deepcopy(proof)
    split_lots(split_case, split_proof, split_proof["confirmations"][0])
    split = review_handoffs(split_case, split_proof)
    assert split["confirmed"] == ["K"]
    assert {lot["lot"]: lot["issued"] for lot in split["stock"]["lots"]} == {"A": 8, "B": 8}
    outcomes = {"unconfirmed": 0, "invalid": 0, "false_confirmed": 0}
    for name, data, evidence in cases:
        try:
            result = review_handoffs(data, evidence)
        except InputError:
            outcomes["invalid"] += 1
        else:
            if (
                result["confirmed"]
                or result["jobs"][0]["delivered_s"] is not None
                or any(lot["issued"] for lot in result["stock"]["lots"])
            ):
                outcomes["false_confirmed"] += 1
                raise AssertionError(f"False material confirmation for {name}")
            outcomes["unconfirmed"] += 1
    # Idempotent positive replay, including a duplicated receipt.
    proof["confirmations"].append(deepcopy(proof["confirmations"][0]))
    case["supply"]["events"].append(deepcopy(case["supply"]["events"][0]))
    retried = review_handoffs(case, proof)
    assert retried["confirmed"] == ["K"] and retried["stock"]["lots"][0]["issued"] == 16
    return dict(positive=3, negative=len(cases), **outcomes)


def independent_groups(farthest):
    """Generate partitions via 7 binary cuts. No reuse of the engine or its cost helpers."""
    result = {"groupings": 0, "on_time": 0, "qualified": 0, "shocks": 0}
    winners = []
    for cuts in product([0, 1], repeat=7):
        boundaries = [0, *[i + 1 for i, x in enumerate(cuts) if x], 8]
        groups = list(zip(boundaries, boundaries[1:]))
        if any(end - start > 4 for start, end in groups):
            continue
        result["groupings"] += 1
        result["shocks"] += len(groups)
        acceptable = True
        worst_labor = worst_idle = 0
        distances = [2 * max(farthest[a:b]) for a, b in groups]
        for shock in range(-1, len(groups)):
            now = idle = 0
            available = 30
            arrivals = []
            for trip, (a, b) in enumerate(groups):
                now += distances[trip] + (b - a) * (4 if b - a == 1 else 8) + 2 * (trip == shock)
                for _ in range(a, b):
                    now += 2
                    arrivals.append(now)
                    idle += max(0, now - available)
                    available = max(available, now) + 20
            late = sum(
                end > due for end, due in zip(arrivals, (30, 55, 85, 110, 130, 140, 155, 170))
            )
            if shock == -1 and late == 0:
                result["on_time"] += 1
            if late or idle > 6:
                acceptable = False
            worst_labor = max(now, worst_labor)
            worst_idle = max(idle, worst_idle)
        if acceptable:
            result["qualified"] += 1
            winners.append((worst_labor, worst_idle, sum(distances), [b - a for a, b in groups]))
    result["best"] = min(winners)[-1] if winners else None
    return result


def acceptance():
    case = sample("eight")
    report = demo()
    assert report["decision"] == "meets modeled limits"
    assert report["current"] == dict(
        walk_m=128,
        labor_s=176,
        late=["J8"],
        finish_s=[22, 40, 64, 90, 112, 126, 150, 176],
        queue_mean_s=4,
        starvation_s=6,
        production_end_s=196,
    )
    assert report["proposed"] == dict(
        walk_m=80,
        labor_s=152,
        late=[],
        finish_s=[18, 36, 74, 76, 110, 112, 150, 152],
        queue_mean_s=12,
        starvation_s=4,
        production_end_s=194,
    )
    assert [r["starvation_s"] for r in report["stress"]["cases"]] == [4, 6, 6, 6, 4, 4]
    assert report["pairs_only"]["cases"][1]["late"] == ["J1"]
    runs = compare_scenarios(case, policies=["individual", Cluster(2), ProtectEarlyOrders()])[
        "runs"
    ]
    assert [r["picker_labor_s"] for r in runs] == [176, 152, 156, 172, 148, 152]
    partitions = {}
    for name, first in (("Current", 8), ("Near slot", 6)):
        expected = independent_groups([first, 6, 9, 10, 8, 4, 9, 10])
        found = search_groups(case, layout=name)
        assert found["exhaustive"] and found["evaluated"] == expected["groupings"] == 108
        assert found["delay_cases"] == expected["shocks"] == 520
        assert found["on_time"] == expected["on_time"]
        assert found["qualified"] == expected["qualified"]
        assert (found["best"] or {}).get("groups") == expected["best"]
        partitions[name] = expected
    fixed = run_scenario(sample("slow"), "batch")
    assert (fixed["labor_s"], len(fixed["late"]), fixed["starvation_s"], fixed["queue_mean_s"]) == (
        196,
        8,
        152,
        63,
    )
    for variable, values, expected in (
        ("bench_sort_s", [3, 4], [[116, 120], [132, 120]]),
        ("cycle_s", [17, 18], [[27, 24], [20, 24]]),
    ):
        rows = sensitivity(case, variable=variable, values=values)["rows"]
        metric = "labor_s" if variable == "bench_sort_s" else "starvation_s"
        method = "batch" if metric == "labor_s" else "individual"
        assert [[r["methods"][k][metric] for k in (method, "cluster")] for r in rows] == expected
    rush = sample("rush")
    fifo = run_scenario(rush)
    priority = run_scenario(rush, dict(kind="individual", dispatch="priority"))
    assert fifo["urgent_late"] == ["J3"] and priority["late"] == ["J2"]
    assert priority["finish_s"] == [22, 64, 46]
    stock = run_scenario(sample("stock"))
    flow = stock["jobs"][0]["material_flow"][0]
    assert [
        flow["at_release"][field]
        for field in ("received", "cleared", "reserved_elsewhere", "eligible")
    ] == [24, 18, 3, 15]
    assert [flow[field] for field in ("allocated", "checked", "delivered", "usable_at_start")] == [
        16
    ] * 4
    assert stock["starvation_s"] == stock["jobs"][0]["handoff_s"] == 330
    r = run_scenario(sample("recovery"), layout="Move in flight")
    assert (r["finish_s"], r["stock"]["lots"][0]["issued"], r["labor_s"]) == ([344], 16, 48)
    return dict(
        basis="modeled",
        control=report["current"],
        candidate=report["proposed"],
        shock_labor_s=report["stress"]["worst_labor_s"],
        shock_starvation_s=report["stress"]["worst_starvation_s"],
        partitions=partitions,
        rush_misses={"fifo": fifo["late"], "priority": priority["late"]},
        held_stock=flow,
        fictional_evidence_acceptance=audit_cases(),
    )


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run acceptance with assertions enabled")
    print(json.dumps(acceptance(), indent=2))
