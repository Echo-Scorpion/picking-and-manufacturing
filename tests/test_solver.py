from unittest import TestCase, mock
from warehouse_sim.catalog import sample


class OptimizationTests(TestCase):
    def test_missing_solver_keeps_feasible_schedule_and_checked_handoffs(self):
        from warehouse_sim.optimization import sequence

        with mock.patch.dict("sys.modules", {"ortools": None, "ortools.sat.python": None}):
            report = sequence(sample("eight"))
        self.assertEqual(report["method"], "fallback")
        self.assertEqual(report["baseline_end_s"], 196)
        self.assertEqual(report["plan"]["production_end_s"], 196)

    def test_scheduler_rejects_unknown_availability(self):
        from warehouse_sim.optimization import sequence
        from warehouse_sim import InputError

        case = sample("stock")
        case["supply"]["events"] = case["supply"]["events"][:3]
        with self.assertRaisesRegex(InputError, "complete"):
            sequence(case)
