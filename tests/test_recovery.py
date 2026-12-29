"""Independent exceptions that should never produce an early usable kit."""

import unittest
from copy import deepcopy

from warehouse_sim import InputError, review_handoffs, run_scenario
from warehouse_sim.catalog import sample
from tests.test_evidence import evidence_fixture


class RecoveryTests(unittest.TestCase):
    def test_zero_handling_cannot_hide_a_moved_item_during_a_break(self):
        case = sample("rush")
        case["rates"]["pick_s"] = 0
        case.update(
            orders=[dict(id="A", due_s=20, lines=[dict(sku="X", qty=1)], repick=["X"])],
            layouts={
                "Test": {
                    "locations": {"X": 0},
                    "moves": [dict(sku="X", at_s=10, location=5, labor_s=1)],
                }
            },
            picker_windows=[[0, 2], [15, 100]],
            centers={"Line 1": dict(opens_s=15, cycle_s=20)},
        )
        result = run_scenario(case)
        self.assertEqual(result["late"], ["A"])
        self.assertEqual(result["finish_s"], [27])
        self.assertEqual(result["walk_m"], 10)
        self.assertEqual(result["labor_s"], 15)
        self.assertEqual(result["starvation_s"], 12)

    def test_repick_uses_the_location_at_staffed_departure(self):
        case = sample("rush")
        move = dict(sku="X", at_s=10, location=5, labor_s=1)
        case.update(
            orders=[dict(id="A", due_s=29, lines=[dict(sku="X", qty=1)], repick=["X"])],
            layouts={"Test": dict(locations={"X": 1}, moves=[move])},
            picker_windows=[[0, 6], [15, 100]],
        )
        for shared in [False, True]:
            case["exclusive_aisles"] = shared
            for time in (10, 15):
                with self.subTest(shared=shared, move=time):
                    move["at_s"] = time
                    result = run_scenario(case)
                    correction = result["trips"][0]["corrections"][0]
                    self.assertEqual(correction["start_s"], 15)
                    self.assertEqual(correction["route"]["walk_m"], 10)
                    self.assertEqual(result["finish_s"], [29])
                    self.assertEqual(result["labor_s"], 21)
                    self.assertEqual(result["late"], [])
            # A move after departure must not silently substitute a different pick.
            move["at_s"] = 16
            with self.assertRaisesRegex(InputError, "repick"):
                run_scenario(case)

    def test_cancel_after_check_keeps_the_inspection_without_completing_delivery(self):
        case = sample("stock")
        case["delivery_s"] = 10
        case["orders"][0]["cancel_s"] = 335
        result = run_scenario(case)
        row = result["jobs"][0]
        self.assertEqual(row["checked_s"], 330)
        self.assertIsNone(row["handoff_s"])
        self.assertIsNone(row["start_s"])
        self.assertEqual(row["material_flow"][0]["checked"], 16)
        self.assertEqual(row["material_flow"][0]["delivered"], 0)
        self.assertEqual(result["stock"]["lots"][0]["issued"], 16)
        self.assertEqual([e["state"] for e in row["history"]][-2:], ["checked", "cancelled"])

    def test_reporting_delay_cannot_justify_inspection_before_receipt(self):
        case, proof = evidence_fixture()
        receipt, clear, reserve, _, _ = case["supply"]["events"]
        receipt["at_s"] = 240
        clear["known_s"] = reserve["known_s"] = 250
        # A late data entry at 250 cannot clear the pieces at 0 before they exist.
        for check in (lambda: review_handoffs(case, proof), lambda: run_scenario(case)):
            with self.assertRaisesRegex(InputError, "held"):
                check()

        # A physically valid inspection can be posted late and still precede dispatch.
        clear["at_s"] = reserve["at_s"] = 245
        self.assertEqual(review_handoffs(case, proof)["confirmed"], ["K"])
        self.assertEqual(run_scenario(case)["finish_s"], [330])

    def test_source_versions_are_frozen_at_the_reporting_cutoff(self):
        case, proof = evidence_fixture()
        case["supply"]["as_of_s"] = 400
        case["source_versions"] = {
            "calendar": {"revision": "holiday-1", "known_s": 10},
            "quantities": {"revision": "box-2", "known_s": 0},
        }
        proof["source_versions"] = {"calendar": "holiday-1", "quantities": "box-2"}
        self.assertEqual(review_handoffs(case, proof)["confirmed"], ["K"])
        self.assertEqual(run_scenario(case)["source_versions"], proof["source_versions"])
        case["source_versions"]["calendar"]["revision"] = "holiday-2"
        with self.assertRaisesRegex(InputError, "source version"):
            review_handoffs(case, proof)
        proof["source_versions"]["calendar"] = "holiday-2"
        case["source_versions"]["calendar"]["known_s"] = 401
        with self.assertRaisesRegex(InputError, "cutoff"):
            review_handoffs(case, proof)
        with self.assertRaisesRegex(InputError, "cutoff"):
            run_scenario(case)

    def test_arrival_receiving_and_job_readiness_are_separate(self):
        # Friday at 15:30 is zero. Tuesday at 08:00 is 88.5 hours later
        # in these fictional offset windows. Monday is closed.
        case = sample("stock")
        opening = 318600
        supply = case["supply"]
        supply["receiving_windows"] = [[opening, opening + 3600]]
        events = supply["events"]
        events[:] = [dict(events[0], id="arrival", kind="arrival")]
        pending = run_scenario(case)
        self.assertEqual(pending["stock"]["opportunities"][0]["receivable_s"], opening)
        self.assertEqual(pending["status"], "incomplete")
        self.assertIsNone(pending["jobs"][0]["handoff_s"])
        events.append(dict(events[0], id="receipt", kind="receive", at_s=opening))
        self.assertIsNone(run_scenario(case)["jobs"][0]["handoff_s"])
        events.append(dict(events[0], id="ok", kind="clear", at_s=opening + 60))
        self.assertEqual(run_scenario(case)["finish_s"], [opening + 90])

    def test_revision_reassignment_never_reuses_a_reservation(self):
        scenario, proof = evidence_fixture()
        reservation = scenario["supply"]["events"][-1]
        reservation["revision"] = "1"
        scenario["orders"][0]["revision"] = "2"
        proof["confirmations"][0]["revision"] = "2"
        self.assertEqual(review_handoffs(scenario, proof)["confirmed"], [])
        model = run_scenario(scenario)
        self.assertEqual(model["status"], "incomplete")
        self.assertEqual(model["stock"]["lots"][0]["issued"], 0)
        reservation["revision"] = "2"
        self.assertEqual(review_handoffs(scenario, proof)["confirmed"], ["K"])

    def test_shortage_wait_and_model_cannot_confirm(self):
        result = run_scenario(sample("stock"))
        row = result["jobs"][0]
        self.assertEqual(row["stock_ready_s"], 300)
        self.assertEqual(row["dispatch_s"], 300)
        self.assertEqual(row["material_wait_s"], 300)
        self.assertEqual(row["handoff_s"], 330)
        self.assertEqual(row["material_status"], "modeled_handoff")
        self.assertEqual(
            [(r["state"], r["at_s"]) for r in row["history"]],
            [
                ("released", 0),
                ("awaiting_stock", 0),
                ("allocated", 300),
                ("picking", 300),
                ("checking", 328),
                ("checked", 330),
                ("handed_off", 330),
                ("processing", 330),
                ("complete", 350),
            ],
        )

    def test_outdated_or_ambiguous_proof_never_reconciles(self):
        scenario, proof = evidence_fixture()
        for field, value in [
            ("passed", False),
            ("revision", "old"),
            ("known_s", 401),
            ("checked_s", 331),
            ("delivered_s", 329),
            ("center", "Elsewhere"),
        ]:
            altered = deepcopy(proof)
            altered["confirmations"][0][field] = value
            if field == "delivered_s":
                altered["confirmations"][0]["checked_s"] = 330
            self.assertFalse(review_handoffs(scenario, altered)["confirmed"])
        scenario["orders"][0]["cancel_s"] = 330
        self.assertEqual(review_handoffs(scenario, proof)["confirmed"], [])
        proof["revision"] = "stale"
        with self.assertRaisesRegex(InputError, "revision"):
            review_handoffs(scenario, proof)

    def test_repick_after_slot_move_must_travel_and_recheck(self):
        s = sample("stock")
        s["layouts"]["Bench"]["moves"] = [{"at_s": 320, "sku": "Clip", "location": 5, "labor_s": 4}]
        s["orders"][0]["repick"] = ["Clip"]
        # One claim of 16. First check fails at 330. Travel to 5 and back,
        # pay one more pick, then check again. The move is a separate labor charge.
        r = run_scenario(s)
        job = r["jobs"][0]
        self.assertEqual(
            (r["walk_m"], r["labor_s"], job["checked_s"], job["handoff_s"]), (36, 48, 344, 344)
        )
        self.assertEqual(r["late"], ["K"])
        self.assertEqual(r["starvation_s"], 344)
        self.assertEqual(r["stock"]["lots"][0]["issued"], 16)
        self.assertEqual(r["trips"][0]["corrections"][0]["route"]["walk_m"], 10)
        self.assertIn("correction", [row["state"] for row in job["history"]])
        self.assertEqual(r["trips"][0]["segments"][-1]["kind"], "recheck")
        with self.assertRaisesRegex(InputError, "repick"):
            s["orders"][0]["repick"] = ["Missing"]
            run_scenario(s)
