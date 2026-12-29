from copy import deepcopy
import unittest

from tests.test_packet import packet
from warehouse_sim import Cluster, Individual, ProtectEarlyOrders, from_packet, run_scenario


def trial():
    data = from_packet(packet(), cycle_s=20, opens_s=30)
    data["layouts"]["Near"] = deepcopy(data["layouts"]["Current"])
    data["layouts"]["Near"]["locations"]["J1.2"] = 6
    return data


class PlanningTests(unittest.TestCase):
    def test_protected_preset_is_the_same_for_named_and_configured_callers(self):
        from warehouse_sim import Policy

        case = trial()
        for policy in (
            "protected",
            {"kind": "protected"},
            Policy("protected"),
            ProtectEarlyOrders(),
        ):
            with self.subTest(policy=policy):
                r = run_scenario(case, policy, layout="Near")
                self.assertEqual([len(t["orders"]) for t in r["trips"]], [1, 1, 2, 2, 2])
                self.assertEqual(r["finish_s"], [18, 36, 74, 76, 110, 112, 150, 152])
                self.assertEqual((r["labor_s"], r["late"], r["starvation_s"]), (152, [], 4))

    def test_protected_overrides_can_use_no_singles_or_the_full_cart(self):
        from warehouse_sim import Policy

        case = trial()
        for policy, groups in (
            ({"kind": "protected", "protect": 0}, [2, 2, 2, 2]),
            (Policy("protected", max_orders=None), [1, 1, 4, 2]),
            ({"kind": "protected", "max_orders": 3}, [1, 1, 3, 3]),
            ({"kind": "protected", "protect": 0, "max_orders": None}, [4, 4]),
            ("cluster", [4, 4]),
        ):
            with self.subTest(policy=policy):
                r = run_scenario(case, policy, layout="Near")
                self.assertEqual([len(t["orders"]) for t in r["trips"]], groups)

    def test_one_infeasible_aisle_booking_does_not_end_the_group_search(self):
        from warehouse_sim import InputError, search_groups

        case = trial()
        case.update(
            orders=[dict(id=key, due_s=40, lines=[dict(sku="X", qty=1)]) for key in ("A", "B")],
            layouts={"Test": {"locations": {"X": 12}}},
            exclusive_aisles=True,
            picker_windows=[[0, 38]],
        )
        # Singles cannot finish. A single pair fits even after the two-second delay.
        answer = search_groups(case)
        self.assertEqual((answer["evaluated"], answer["rejected"], answer["qualified"]), (2, 1, 1))
        self.assertEqual(answer["best"]["groups"], [2])
        self.assertEqual(answer["best"]["worst_labor_s"], 38)
        self.assertEqual(answer["best"]["worst_starvation_s"], 6)
        self.assertTrue(answer["exhaustive"])
        # Shared malformed data must still be reported to the caller.
        del case["layouts"]["Test"]["locations"]["X"]
        with self.assertRaisesRegex(InputError, "No location"):
            search_groups(case)

    def test_instant_check_still_needs_a_staffed_bench(self):
        case = trial()
        case["orders"] = case["orders"][:1]
        case["rates"]["check_s"] = 0
        case.update(sorters=1, sorter_windows=[])
        with self.assertRaisesRegex(ValueError, "staffed window"):
            run_scenario(case)
        # The trip is back at 20, exactly when the first bench window closes.
        case["sorter_windows"] = [[0, 20], [32, 50]]
        result = run_scenario(case)
        row = result["jobs"][0]
        self.assertEqual((row["check_start_s"], row["checked_s"], row["handoff_s"]), (32, 32, 32))
        self.assertEqual(result["bench_wait_s"], 12)
        self.assertEqual(result["labor_s"], 20)
        self.assertEqual(result["starvation_s"], 2)
        self.assertEqual(result["late"], ["J1"])

    def test_labor_and_service_switch_at_different_values(self):
        from warehouse_sim import sensitivity

        report = sensitivity(trial(), variable="bench_sort_s", values=[3, 4])
        self.assertEqual(report["rows"][0]["leaders"]["labor_s"], ["batch"])
        self.assertEqual(report["rows"][1]["leaders"]["labor_s"], ["cluster"])
        self.assertEqual(report["rows"][0]["methods"]["individual"]["queue_mean_s"], 4)
        report = sensitivity(trial(), variable="cycle_s", values=[17, 18])
        self.assertEqual(report["rows"][0]["leaders"]["starvation_s"], ["cluster"])
        self.assertEqual(report["rows"][1]["leaders"]["starvation_s"], ["individual"])
        report = sensitivity(from_packet(packet()), values=[1])
        self.assertIsNone(report["rows"][0]["leaders"]["starvation_s"])
        with self.assertRaises(ValueError):
            sensitivity(trial(), values=[])

    def test_exhaustive_small_comparison_independent_counts(self):
        from warehouse_sim import search_groups

        for layout, nominal, robust in [("Current", 10, 0), ("Near", 49, 5)]:
            answer = search_groups(trial(), layout=layout)
            self.assertTrue(answer["exhaustive"])
            self.assertEqual(answer["evaluated"], 108)
            self.assertEqual(answer["delay_cases"], 520)
            self.assertEqual(answer["on_time"], nominal)
            self.assertEqual(answer["qualified"], robust)
            if robust:
                self.assertEqual(answer["best"]["groups"], [1, 1, 2, 2, 2])
                self.assertEqual(answer["best"]["worst_labor_s"], 154)
            else:
                self.assertIsNone(answer["best"])

    def test_no_feasible_claim_on_limited_scan(self):
        from warehouse_sim import search_groups

        result = search_groups(trial(), layout="Near", limit=1)
        self.assertFalse(result["exhaustive"])
        self.assertEqual(result["evaluated"], 1)
        self.assertIsNone(result["best"])

    def test_compare_shared_demand_and_two_layouts(self):
        from warehouse_sim import compare_scenarios

        result = compare_scenarios(
            demand=trial(),
            baseline="Current",
            candidate="Near",
            policies=[Individual(), Cluster(2), ProtectEarlyOrders(2, 2)],
        )
        self.assertEqual([r["labor_s"] for r in result["runs"]], [176, 152, 156, 172, 148, 152])
        self.assertEqual(result["runs"][4]["starvation_s"], 0)

    def test_rush_at_first_safe_boundary_and_optional_spare_worker(self):
        data = trial()
        data["orders"] = data["orders"][:3]
        data["orders"][2].update(priority=9, release_s=5, due_s=52)
        data["centers"]["Line 1"]["sequence"] = "priority"
        fifo = run_scenario(data)
        rush = run_scenario(data, dict(kind="individual", dispatch="priority"))
        self.assertEqual(fifo["urgent_late"], ["J3"])
        self.assertEqual(rush["finish_s"], [22, 64, 46])
        self.assertEqual(rush["urgent_late"], [])
        self.assertEqual(rush["production"][1]["id"], "J3")
        data["pickers"] = 2
        spare = run_scenario(data, dict(kind="individual", dispatch="priority", reserve_rush=True))
        self.assertEqual(spare["jobs"][2]["handoff_s"], 29)

    def test_sorting_can_overlap_but_labor_cannot_disappear(self):
        case = trial()
        case["rates"]["bench_sort_s"] = 8
        case["sorters"] = 1
        r = run_scenario(case, dict(kind="batch", max_orders=4))
        self.assertEqual(r["picker_labor_s"], 72)
        self.assertEqual(r["bench_labor_s"], 144)
        self.assertEqual(r["labor_s"], 216)
        self.assertEqual(r["elapsed_s"], 180)
        self.assertEqual(r["trips"][1]["bench_start_s"], 108)
        self.assertEqual(r["bench_wait_s"], 36)

    def test_precedence_and_calendar_limits(self):
        case = trial()
        case["orders"] = case["orders"][:2]
        case["orders"][1].update(center="Line 2", requires=["J1"])
        case["centers"]["Line 2"] = dict(cycle_s=3, windows=[[35, 51], [67, 90]])
        r = run_scenario(case)
        self.assertEqual(r["jobs"][1]["end_s"], 69)
        self.assertEqual(r["jobs"][1]["starved_s"], 0)
        case["centers"]["Line 2"]["continuous"] = True
        self.assertEqual(run_scenario(case)["jobs"][1]["start_s"], 67)

    def test_failed_blocked_and_unstaffed_intervals_are_not_starvation(self):
        case = trial()
        case["orders"] = case["orders"][:1]
        case["centers"]["Line 1"].update(
            opens_s=0,
            windows=[[0, 12], [14, 100]],
            interruptions=[
                dict(kind="failed", start_s=2, end_s=8),
                dict(kind="blocked", start_s=10, end_s=16),
                dict(kind="maintenance", start_s=24, end_s=30),
            ],
        )
        result = run_scenario(case)
        self.assertEqual(result["production"][0]["gaps"], [[0, 2], [8, 10], [16, 22]])
        self.assertEqual(result["starvation_s"], 10)
        self.assertEqual(result["production"][0]["spans"], [[22, 24], [30, 48]])
        self.assertEqual(result["production_end_s"], 48)
        self.assertEqual(
            result["unavailable_s"]["Line 1"], {"failed": 6, "blocked": 4, "maintenance": 6}
        )
        case["centers"]["Line 1"]["continuous"] = True
        uninterrupted = run_scenario(case)
        self.assertEqual(uninterrupted["starvation_s"], 0)
        self.assertEqual(uninterrupted["jobs"][0]["start_s"], 30)

    def test_adjacent_staffed_windows_fit_a_continuous_job(self):
        case = trial()
        case["orders"] = case["orders"][:1]
        case["centers"]["Line 1"].update(windows=[[30, 41], [41, 50]], continuous=True)
        self.assertEqual(run_scenario(case)["production_end_s"], 50)

    def test_alternate_station_starts_once_and_releases_dependency(self):
        case = trial()
        case["orders"] = case["orders"][:2]
        case["orders"][0].update(alternates=["Spare"], setup_s=4)
        case["orders"][1]["requires"] = ["J1"]
        case["centers"]["Spare"] = dict(cycle_s=20, opens_s=10)
        result = run_scenario(case)
        self.assertEqual([r["center"] for r in result["production"]], ["Spare", "Line 1"])
        self.assertEqual(result["jobs"][0]["end_s"], 46)
        self.assertEqual(result["jobs"][1]["start_s"], 46)
        self.assertEqual(result["starvation_s"], 12)
        self.assertEqual(result["production_end_s"], 66)
