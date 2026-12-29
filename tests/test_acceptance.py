"""Explicit release checks for the stock and grouping counterexamples."""

from unittest import TestCase

from tools.acceptance import audit_cases, independent_groups


class AcceptanceSuite(TestCase):
    def test_zero_false_confirmed_handoffs(self):
        result = audit_cases()
        self.assertGreaterEqual(result["negative"], 38)
        self.assertEqual(result["false_confirmed"], 0)
        self.assertEqual(result["positive"], 3)
        self.assertEqual(result["invalid"] + result["unconfirmed"], result["negative"])

    def test_independent_grouping_counts(self):
        for far, nominal, robust in [(8, 10, 0), (6, 49, 5)]:
            report = independent_groups([far, 6, 9, 10, 8, 4, 9, 10])
            self.assertEqual(report["groupings"], 108)
            self.assertEqual(report["shocks"], 520)
            self.assertEqual(report["on_time"], nominal)
            self.assertEqual(report["qualified"], robust)
