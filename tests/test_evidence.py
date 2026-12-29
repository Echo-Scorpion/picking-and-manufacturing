from copy import deepcopy
import unittest

from tests.test_material import material_case, receipt


def evidence_fixture():
    case = material_case()
    case["supply"]["events"].append(receipt("P", "reserve", 16, 300, owner="K"))
    evidence = dict(
        schema="warehouse.handoffs.v1",
        revision="1",
        as_of_s=400,
        confirmations=[
            dict(
                id="H1",
                order="K",
                revision="1",
                center="Line 1",
                allocated_s=300,
                checked_s=328,
                delivered_s=330,
                known_s=331,
                passed=True,
                lots=[dict(sku="Clip", lot="A", qty=16)],
            )
        ],
    )
    return case, evidence


class EvidenceTests(unittest.TestCase):
    def test_late_release_cannot_consume_a_future_replacement_reservation(self):
        from warehouse_sim import review_handoffs

        case, proof = evidence_fixture()
        case["orders"][0].update(release_s=5, lines=[dict(sku="Clip", qty=3)])
        case["supply"]["events"] = [
            receipt("R", "receive", 6),
            receipt("C", "clear", 6),
            receipt("P", "reserve", 3, owner="K"),
            receipt("L", "release", 3, 1, owner="K", known_s=9),
            receipt("N", "reserve", 3, 7, owner="K"),
        ]
        proof["confirmations"][0].update(
            allocated_s=5,
            checked_s=33,
            delivered_s=35,
            known_s=36,
            lots=[dict(sku="Clip", lot="A", qty=3)],
        )
        answer = review_handoffs(case, proof)
        self.assertEqual(answer["confirmed"], [])
        self.assertEqual(answer["stock"]["lots"][0]["issued"], 0)
        # At time 10 the registration and the physical state agree again.
        proof["confirmations"][0].update(allocated_s=10)
        self.assertEqual(review_handoffs(case, proof)["confirmed"], ["K"])

    def test_reported_split_uses_scanned_lots_without_substitution(self):
        from warehouse_sim import review_handoffs, run_scenario

        case, evidence = evidence_fixture()
        case["supply"]["events"].extend(
            dict(receipt("B-" + kind, kind, 8, 300, **fields), lot="B")
            for kind, fields in [
                ("receive", {}),
                ("clear", {}),
                ("reserve", {"owner": "K"}),
            ]
        )
        # The planner uses A first. A checker instead scanned eight of each.
        self.assertEqual(run_scenario(case)["jobs"][0]["allocation"][0]["lot"], "A")
        confirmation = evidence["confirmations"][0]
        confirmation["lots"] = [
            dict(sku="Clip", lot="B", qty=3),
            dict(sku="Clip", lot="A", qty=8),
            dict(sku="Clip", lot="B", qty=5),
        ]
        before = deepcopy((case, evidence))
        proof = review_handoffs(case, evidence)
        self.assertEqual(proof["confirmed"], ["K"])
        confirmed = proof["jobs"][0]
        self.assertEqual(
            (confirmed["allocated_s"], confirmed["checked_s"], confirmed["delivered_s"]),
            (300, 328, 330),
        )
        self.assertEqual(
            confirmed["lots"],
            [dict(sku="Clip", lot="A", qty=8), dict(sku="Clip", lot="B", qty=8)],
        )
        self.assertNotIn("start_s", confirmed)
        self.assertEqual((case, evidence), before)
        lots = {lot["lot"]: lot for lot in proof["stock"]["lots"]}
        self.assertEqual((lots["A"]["issued"], lots["B"]["issued"]), (8, 8))
        self.assertEqual(lots["A"]["reserved"], {"K": 8, "Other": 3})
        self.assertEqual(lots["B"]["reserved"], {})

        # Nine pieces of B are impossible even though A can cover the difference.
        confirmation["lots"][1]["qty"] = 7
        confirmation["lots"][2]["qty"] = 6
        proof = review_handoffs(case, evidence)
        self.assertEqual(proof["confirmed"], [])
        self.assertEqual(sum(lot["issued"] for lot in proof["stock"]["lots"]), 0)

    def test_confirmation_requires_all_evidence(self):
        from warehouse_sim import review_handoffs

        case, evidence = evidence_fixture()
        answer = review_handoffs(case, evidence)
        self.assertEqual(answer["confirmed"], ["K"])
        self.assertEqual(answer["jobs"][0]["delivered_s"], 330)
        for change in (
            {"revision": "0"},
            {"center": "Other"},
            {"passed": False},
            {"delivered_s": 320},
            {"allocated_s": 299},
            {"known_s": 401},
            {"lots": [{"sku": "Clip", "lot": "A", "qty": 15}]},
            {"lots": [{"sku": "Clip", "lot": "B", "qty": 16}]},
        ):
            with self.subTest(change=change):
                changed = deepcopy(evidence)
                changed["confirmations"][0].update(change)
                result = review_handoffs(case, changed)
                self.assertEqual(result["confirmed"], [])
                self.assertIsNone(result["jobs"][0]["delivered_s"])

    def test_promise_partial_receipt_duplicate_or_stale_evidence_never_fills_a_gap(self):
        from warehouse_sim import review_handoffs

        case, evidence = evidence_fixture()
        evidence["confirmations"].append(deepcopy(evidence["confirmations"][0]))
        self.assertEqual(review_handoffs(case, evidence)["confirmed"], ["K"])
        evidence["confirmations"][1]["id"] = "H2"
        self.assertEqual(review_handoffs(case, evidence)["confirmed"], [])
        evidence["confirmations"].pop()
        case["supply"]["events"].pop()
        self.assertEqual(review_handoffs(case, evidence)["confirmed"], [])
        evidence["confirmations"] = []
        self.assertEqual(review_handoffs(case, evidence)["confirmed"], [])
