"""Small generated profiles. Expectations use an independent arithmetic oracle."""

from collections import Counter, defaultdict
from copy import deepcopy
from random import Random
import unittest

from warehouse_sim import InputError, compare, from_packet, run_scenario
from warehouse_sim.catalog import sample


def oracle(p, method):
    n = len(p["orders"])
    size = {"individual": 1, "cluster": p["totes"], "batch": n}[method]
    extra = {"individual": 0, "cluster": p["tote_drop_s"], "batch": p["bench_sort_s"]}[method]
    finish = []
    distance = time = 0
    for start in range(0, n, size):
        orders = p["orders"][start : start + size]
        picks = [at for o in orders for at in o["picks_m"]]
        d = max(picks) * 2
        distance += d
        time += p["seconds_per_m"] * d + len(picks) * (p["pick_s"] + extra)
        for _ in orders:
            time += p["check_s"]
            finish.append(time)
    return dict(
        walk_m=distance,
        finish_s=finish,
        elapsed_s=time,
        late=[o["id"] for o, t in zip(p["orders"], finish) if t > o["due_s"]],
    )


def packets(seed=95):
    rng = Random(seed)
    for _ in range(75):
        yield dict(
            seconds_per_m=rng.randint(1, 5),
            totes=rng.randint(1, 6),
            pick_s=rng.randint(0, 4),
            tote_drop_s=rng.randint(0, 4),
            bench_sort_s=rng.randint(0, 6),
            check_s=rng.randint(0, 4),
            orders=[
                dict(
                    id="case " + str(j),
                    due_s=rng.randint(-2, 230),
                    picks_m=[rng.randrange(6) for _ in range(rng.randint(1, 5))],
                )
                for j in range(rng.randint(1, 12))
            ],
        )


class Invariants(unittest.TestCase):
    def test_compatibility_cannot_be_certified_from_missing_families(self):
        data = sample("rush")
        data["cart"] = {"incompatible": [["blue", "red"]]}
        with self.assertRaisesRegex(InputError, "family"):
            run_scenario(data, "batch")

    def test_disruption_cannot_target_a_missing_or_unsafe_departure(self):
        case = sample("stock")
        for shock in (
            {"trip": 2, "delay_s": 2},
            {"trip": 1, "delay_s": -1},
            {"trip": True, "delay_s": 1},
        ):
            with self.assertRaises(InputError):
                run_scenario(case, disruption=shock)

    def test_group_never_stalls_when_a_job_is_too_large(self):
        data = sample("rush")
        data["cart"] = {"max_orders": 1}
        with self.assertRaisesRegex(InputError, "group|dispatch"):
            run_scenario(data, {"kind": "groups", "groups": [2, 1]})

    def test_oversized_batches_preserve_every_line(self):
        data = sample("eight")
        data["cart"] = {"max_orders": 3}
        r = run_scenario(data, "batch")
        self.assertEqual([len(t["orders"]) for t in r["trips"]], [3, 3, 2])
        self.assertEqual(sum(t["costs"]["sort_s"] for t in r["trips"]), 32)

    def test_225_generated_wave_method_pairs(self):
        for packet in packets():
            input_copy = deepcopy(packet)
            for method, output in compare(packet)["methods"].items():
                expected = oracle(packet, method)
                self.assertEqual(output, expected)
                result = run_scenario(from_packet(packet), method)
                self.assertEqual({k: result[k] for k in expected}, expected)
                self.assertEqual(result["labor_s"], expected["elapsed_s"])
            self.assertEqual(input_copy, packet)

    def test_no_missing_work_or_resource_overlap(self):
        rng = Random(137)
        for packet in packets():
            case = from_packet(packet, cycle_s=rng.randint(1, 25))
            case.update(
                pickers=rng.randint(1, 3),
                sorters=rng.randint(0, 2),
                exclusive_aisles=rng.choice([False, True]),
                delivery_s=rng.randint(0, 3),
            )
            case["picker_windows"] = [[0, 15], [25, 100000]]
            case["centers"]["Line 1"]["sequence"] = rng.choice(["ready", "fixed", "priority"])
            for order in case["orders"]:
                order.update(priority=rng.randrange(3), release_s=rng.randrange(20))
                if rng.random() < 0.2:
                    order["correction_s"] = rng.randint(0, 6)
            method = rng.choice(["individual", "cluster", "batch", "protected"])
            case["cart"] = {"max_orders": rng.randint(1, 3)}
            result = run_scenario(case, dict(kind=method, dispatch="priority"))
            picked = Counter(x["sku"] for trip in result["trips"] for x in trip["route"]["pickups"])
            self.assertEqual(picked, Counter(x["sku"] for o in case["orders"] for x in o["lines"]))
            self.assertEqual(
                Counter(j for t in result["trips"] for j in t["orders"]),
                Counter(o["id"] for o in case["orders"]),
            )
            active = defaultdict(list)
            person_seconds = 0
            for trip in result["trips"]:
                self.assertLessEqual(len(trip["orders"]), case["cart"]["max_orders"])
                for s in trip["segments"]:
                    active[s["resource"]].append((s["start_s"], s["end_s"]))
                    person_seconds += s["end_s"] - s["start_s"]
            self.assertEqual(person_seconds, result["labor_s"])
            for stage in result["production"]:
                active[stage["center"]].extend(stage["spans"])
            for intervals in active.values():
                intervals.sort()
                for prev, nxt in zip(intervals, intervals[1:]):
                    self.assertLessEqual(prev[1], nxt[0])
            for job in result["jobs"]:
                times = [x["at_s"] for x in job["history"]]
                self.assertEqual(times, sorted(times))
                self.assertLessEqual(job["release_s"], job["dispatch_s"])
                self.assertLessEqual(job["checked_s"], job["handoff_s"])
                self.assertLessEqual(job["handoff_s"], job["start_s"])
                self.assertEqual(job["late"], job["handoff_s"] > job["due_s"])

    def test_zero_distances_cost_real_handling_and_no_fake_wait(self):
        p = next(packets())
        p.update(pick_s=0, check_s=0, tote_drop_s=0, bench_sort_s=0)
        for o in p["orders"]:
            o["picks_m"] = [0, 0]
        r = run_scenario(from_packet(p, cycle_s=1), "batch")
        self.assertEqual(r["labor_s"], 0)
        self.assertEqual(r["finish_s"], [0] * len(p["orders"]))
        self.assertEqual(r["trips"][0]["route"]["origin_picks"], len(p["orders"]) * 2)

    def test_stale_inputs_cannot_consume_or_double_issue(self):
        case = sample("stock")
        case["orders"][0]["cancel_s"] = 315
        r = run_scenario(case)
        self.assertEqual(r["jobs"][0]["material_status"], "reconcile")
        self.assertIsNone(r["jobs"][0]["handoff_s"])
        self.assertFalse(r["production"])
        self.assertEqual(r["stock"]["lots"][0]["issued"], 16)
        case["orders"][0]["cancel_s"] = 200
        r = run_scenario(case)
        self.assertFalse(r["trips"])
        self.assertEqual(r["stock"]["lots"][0]["issued"], 0)

    def test_terminal_missing_knowledge_and_invalid_configs(self):
        for patch in [
            {"pickers": True},
            {"sorters": -5},
            {"delivery_s": 1.5},
            {"picker_windows": [[3, 4], [2, 3]]},
            {"cart": {"weight_g": 5}},
        ]:
            with self.subTest(patch=patch):
                with self.assertRaises(InputError):
                    run_scenario(dict(sample("stock"), **patch))
        case = sample("rush")
        case["orders"][0]["requires"] = ["J2"]
        case["orders"][1]["requires"] = ["J1"]
        result = run_scenario(case)
        self.assertEqual(result["schedule_status"], "incomplete")
        self.assertIsNone(result["starvation_s"])
        self.assertIsNone(result["production_end_s"])
