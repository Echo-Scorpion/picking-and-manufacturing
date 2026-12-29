"""Fictional, deliberately adversarial stock and receiving cases."""

import unittest
from copy import deepcopy

from warehouse_sim import InputError, from_packet, run_scenario
from tests.test_packet import packet


def receipt(event, kind, qty, at=0, **details):
    return dict(id=event, kind=kind, sku="Clip", lot="A", qty=qty, at_s=at, **details)


def material_case():
    case = from_packet(packet(), cycle_s=20)
    case["orders"] = [dict(id="K", due_s=330, revision="1", lines=[dict(sku="Clip", qty=16)])]
    case["layouts"] = {"Current": {"locations": {"Clip": 13}}}
    case["supply"] = {
        "pack_sizes": {"Clip": {"box": 12}},
        "events": [
            receipt("R", "receive", 2, unit="box"),
            receipt("C", "clear", 18),
            receipt("X", "reserve", 3, owner="Other"),
            receipt("Q", "clear", 1, 300),
        ],
    }
    return case


class StockTests(unittest.TestCase):
    def test_delayed_hold_blocks_an_apparent_balance_until_a_known_clearance(self):
        case = material_case()
        case["orders"][0].update(release_s=5, lines=[dict(sku="Clip", qty=3)])
        case["supply"]["events"] = [
            receipt("R", "receive", 3),
            receipt("C", "clear", 3),
            receipt("H", "hold", 3, 1, known_s=9),
            receipt("New", "receive", 3, 7),
            receipt("OK", "clear", 3, 7),
        ]
        result = run_scenario(case)
        row = result["jobs"][0]
        self.assertEqual(row["dispatch_s"], 7)
        self.assertEqual(row["material_flow"][0]["at_release"]["eligible"], 0)
        self.assertEqual(row["material_wait_s"], 2)
        self.assertEqual(result["stock"]["lots"][0]["held"], 3)
        # Unrecorded replacement stock cannot cover the earlier hold either.
        case["supply"]["events"][-1]["known_s"] = 10
        case["orders"][0]["release_s"] = 8
        self.assertEqual(run_scenario(case)["jobs"][0]["dispatch_s"], 10)

    def test_material_quantities_follow_release_delivery_and_machine_eligibility(self):
        case = material_case()
        case["orders"][0]["lines"] = [dict(sku="Clip", qty=6), dict(sku="Clip", qty=10)]
        case["delivery_s"] = 3
        case["centers"]["Line 1"]["windows"] = [[0, 10], [350, 400]]
        row = run_scenario(case)["jobs"][0]
        self.assertEqual((row["checked_s"], row["handoff_s"], row["start_s"]), (332, 335, 350))
        self.assertEqual(len(row["material_flow"]), 1)
        flow = row["material_flow"][0]
        self.assertEqual((flow["sku"], flow["required"]), ("Clip", 16))
        released = flow["at_release"]
        self.assertEqual((released["received"], released["held"], released["cleared"]), (24, 6, 18))
        self.assertEqual((released["reserved_elsewhere"], released["eligible"]), (3, 15))
        for step in ("allocated", "checked", "delivered", "usable_at_start"):
            self.assertEqual(flow[step], 16)

        # A verified handoff without a machine calendar is not a production start.
        del case["centers"]
        delivered = run_scenario(case)["jobs"][0]["material_flow"][0]
        self.assertEqual(delivered["delivered"], 16)
        self.assertIsNone(delivered["usable_at_start"])
        case["supply"]["events"].pop()
        short = run_scenario(case)["jobs"][0]["material_flow"][0]
        self.assertEqual((short["allocated"], short["checked"], short["delivered"]), (0, 0, 0))
        self.assertIsNone(short["usable_at_start"])

    def test_receipt_is_not_clearance(self):
        case = material_case()
        result = run_scenario(case)
        row = result["jobs"][0]
        self.assertEqual(row["dispatch_s"], 300)
        self.assertEqual(row["handoff_s"], 330)
        self.assertEqual(row["supply_status"], "allocated")
        self.assertEqual(result["starvation_s"], 330)
        self.assertFalse(row["late"])
        self.assertEqual(result["labor_s"], 30)
        stock = result["stock"]["lots"][0]
        self.assertEqual((stock["received"], stock["held"], stock["issued"]), (24, 5, 16))
        self.assertEqual(stock["reserved"], {"Other": 3})

    def test_no_clearance_cannot_win_and_unknown_is_not_zero(self):
        case = material_case()
        case["supply"]["events"][-1]["kind"] = "promise"
        r = run_scenario(case)
        self.assertEqual(r["status"], "incomplete")
        self.assertEqual(r["jobs"][0]["short"], {"Clip": 1})
        self.assertIsNone(r["elapsed_s"])
        self.assertIsNone(r["starvation_s"])
        self.assertIsNone(r["jobs"][0]["late"])
        self.assertEqual(r["stock"]["lots"][0]["free"], 15)

    def test_snapshot_cutoff_and_duplicate_detection(self):
        case = material_case()
        supply = case["supply"]
        supply["events"].append(deepcopy(supply["events"][0]))
        supply["events"][-2]["known_s"] = 600
        supply["as_of_s"] = 350
        r = run_scenario(case)
        self.assertEqual(r["jobs"][0]["state"], "awaiting_stock")
        self.assertEqual(r["stock"]["duplicates"], ["R"])
        self.assertEqual(r["stock"]["excluded"], ["Q"])
        supply["events"][-1]["qty"] = 3
        with self.assertRaisesRegex(InputError, "Conflicting"):
            run_scenario(case)

    def test_reserved_material_cannot_be_stolen_and_lots_cannot_be_mixed_up(self):
        case = material_case()
        case["orders"].append(dict(id="Other", lines=[dict(sku="Clip", qty=3)], due_s=30))
        r = run_scenario(case)
        self.assertEqual(r["finish_s"], [330, 30])
        self.assertEqual(r["stock"]["lots"][0]["issued"], 19)
        case["supply"]["events"][1]["lot"] = "Unknown"
        with self.assertRaisesRegex(InputError, "held"):
            run_scenario(case)

    def test_only_staffed_time_can_starve_and_receiving_cutoff_is_exclusive(self):
        case = material_case()
        case["centers"]["Line 1"]["windows"] = [[0, 10], [300, 400]]
        case["supply"]["receiving_windows"] = [[0, 10], [300, 400]]
        case["supply"]["events"].append(receipt("D", "arrival", 1, 10))
        result = run_scenario(case)
        self.assertEqual(result["starvation_s"], 40)
        self.assertEqual(result["stock"]["opportunities"][0]["receivable_s"], 300)
        case["supply"]["events"][0]["at_s"] = 10
        with self.assertRaisesRegex(InputError, "receiving"):
            run_scenario(case)

    def test_replenishment_transfers_existing_stock_and_charges_a_worker(self):
        case = material_case()
        supply = case["supply"]
        supply["events"] = [
            receipt("R", "receive", 16),
            receipt("C", "clear", 16, to="reserve"),
            receipt("T", "replenish", 16, duration_s=8),
        ]
        supply["replenisher_windows"] = [[0, 3], [15, 60]]
        r = run_scenario(case)
        self.assertEqual(r["jobs"][0]["dispatch_s"], 20)
        self.assertEqual(r["labor_s"], 38)
        self.assertEqual(r["stock"]["lots"][0]["back"], 0)
        supply["events"][2]["qty"] = 17
        with self.assertRaises(InputError):
            run_scenario(case)
