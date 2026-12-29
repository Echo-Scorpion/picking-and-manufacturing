from copy import deepcopy
import unittest

from tests.test_packet import packet


class ScenarioTests(unittest.TestCase):
    def test_throughput_needs_a_complete_and_positive_labor_denominator(self):
        from warehouse_sim import run_scenario
        from warehouse_sim.catalog import sample

        self.assertEqual(run_scenario(sample("eight"))["correct_per_labor_hour"], 163.636)
        shortage = sample("stock")
        shortage["supply"]["events"] = shortage["supply"]["events"][:3]
        self.assertIsNone(run_scenario(shortage)["correct_per_labor_hour"])
        free = sample("stock")
        free["layouts"]["Bench"]["locations"]["Clip"] = 0
        free["rates"].update(check_s=0, pick_s=0)
        self.assertIsNone(run_scenario(free)["correct_per_labor_hour"])

    def setUp(self):
        from warehouse_sim import from_packet

        self.study = from_packet(packet(), cycle_s=20, opens_s=30)
        self.study["layouts"]["Near"] = deepcopy(self.study["layouts"]["Current"])
        self.study["layouts"]["Near"]["locations"]["J1.2"] = 6

    def test_worker_and_machine_clocks_diverge(self):
        from warehouse_sim import run_scenario

        for method, labor, queue, idle, end in [
            ("individual", 176, 4, 6, 196),
            ("cluster", 120, 37, 24, 214),
            ("batch", 100, 63, 56, 246),
        ]:
            result = run_scenario(self.study, method)
            self.assertEqual(result["labor_s"], labor)
            self.assertEqual(result["queue_mean_s"], queue)
            self.assertEqual(result["starvation_s"], idle)
            self.assertEqual(result["production_end_s"], end)
        self.study["rates"]["bench_sort_s"] = 8
        slow = run_scenario(self.study, "batch")
        self.assertEqual(slow["late"], [f"J{x}" for x in range(1, 9)])
        self.assertEqual(slow["starvation_s"], 152)
        self.assertEqual(slow["production_end_s"], 342)

    def test_protected_plan_and_all_distinct_delay_placements(self):
        from warehouse_sim import run_scenario, ProtectEarlyOrders

        before = deepcopy(self.study)
        for trip in range(6):
            disruption = {"trip": trip, "delay_s": 2} if trip else None
            r = run_scenario(
                self.study, ProtectEarlyOrders(2, 2), layout="Near", disruption=disruption
            )
            self.assertEqual(r["late"], [])
            self.assertEqual(r["labor_s"], 154 if trip else 152)
            self.assertLessEqual(r["starvation_s"], 6)
            self.assertEqual(r["walk_m"], 80)
            if not trip:
                self.assertEqual(r["finish_s"], [18, 36, 74, 76, 110, 112, 150, 152])
                self.assertEqual(r["jobs"][2]["starved_s"], 4)
                self.assertEqual(r["queue_mean_s"], 12)
        self.assertEqual(before, self.study)

    def test_all_packet_cases_through_scenario_caller(self):
        from warehouse_sim import run_scenario, from_packet, compare

        for case in [
            "01-eight-orders",
            "02-slow-sort",
            "03-partial-cart",
            "04-three-way-tie",
            "06-repeated-stop",
        ]:
            data = packet(case)
            for method, expected in compare(data)["methods"].items():
                result = run_scenario(from_packet(data), method)
                self.assertIsNone(result["starvation_s"])
                for key, value in expected.items():
                    self.assertEqual(result[key], value, (case, method, key))

    def test_recheck_and_travel_for_a_failed_check(self):
        from warehouse_sim import run_scenario

        self.study["orders"][0]["correction_s"] = 7
        self.study["delivery_s"] = 3
        r = run_scenario(self.study, "individual")
        # Original check at 22, correction at 29, independent check 31, delivery 34.
        self.assertEqual(r["jobs"][0]["checked_s"], 31)
        self.assertEqual(r["jobs"][0]["handoff_s"], 34)
        self.assertEqual(r["trips"][0]["end_s"], 34)
        self.assertIn("J1", r["late"])
