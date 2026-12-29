"""Integration proof for optional Python dependencies. Fail on missing extras."""

from warehouse_sim import run_scenario, ProtectEarlyOrders
from warehouse_sim.catalog import sample
from warehouse_sim.optimization import sequence, replay_queue


def main():
    data = sample("eight")
    for name in ("eight", "slow"):
        for policy in ("individual", "cluster", "batch", ProtectEarlyOrders()):
            for layout in data["layouts"]:
                result = run_scenario(sample(name), policy, layout=layout)
                checked = replay_queue(result, opens_s=30, cycle_s=20)
                assert checked["starvation_s"] == result["starvation_s"]
                assert checked["queue_mean_s"] == result["queue_mean_s"]
                assert checked["production_end_s"] == result["production_end_s"]
    print("SimPy matched all 16 independent single-line replays")
    routed = run_scenario(
        sample("crossing"),
        {"kind": "cluster", "route": "ortools", "budget_ms": 5000},
        layout="Rear crossover",
    )
    assert routed["trips"][0]["route"]["solver"] == "OR-Tools"
    assert routed["walk_m"] == 28
    print("OR-Tools visited every required stop in 28 m")
    # Both are available, but an early rush pick causes the first FIFO job to arrive later.
    case = sample("rush")
    case["centers"]["Line 1"].update(sequence="fixed", opens_s=0)
    alternative = sequence(case, {"kind": "individual", "dispatch": "priority"}, budget_ms=5000)
    assert alternative["method"] == "CP-SAT", alternative["status"]
    assert alternative["baseline_end_s"] == 104
    assert alternative["plan"]["production_end_s"] == 86
    assert [r["id"] for r in alternative["plan"]["production"]] == ["J1", "J3", "J2"]
    print("CP-SAT rescheduled the three jobs from 104 to 86 modeled seconds")


if __name__ == "__main__":
    main()
