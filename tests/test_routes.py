import unittest
from copy import deepcopy

from warehouse_sim import InputError, from_packet, run_scenario
from tests.test_packet import packet


def crossing():
    case = from_packet(packet(), cycle_s=24, opens_s=40)
    case["orders"] = [dict(id="K", due_s=40, lines=[dict(sku=x, qty=1) for x in ("a", "b")])]
    network = dict(
        depot="D",
        nodes={"D": [0, 0], "X": [0, 2], "A": [0, 10], "B": [4, 10], "Y": [4, 2], "Z": [4, 0]},
        edges=[["D", "X", 2], ["X", "A", 8], ["Z", "Y", 2], ["Y", "B", 8], ["D", "Z", 4]],
    )
    old = dict(locations={"a": "A", "b": "B"}, network=network)
    new = deepcopy(old)
    new["network"]["edges"].append(["A", "B", 4])
    case["layouts"] = {"Front only": old, "Rear crossover": new}
    return case


class Routes(unittest.TestCase):
    def test_relocation_requires_a_free_slot(self):
        from warehouse_sim.catalog import sample

        case = sample("eight")
        self.assertEqual(run_scenario(case, layout="Near slot")["storage"]["free_slots"], 1)
        candidate = case["layouts"]["Near slot"]
        slot = next(row for row in candidate["bins"] if row["location"] == 6)
        slot["slots"] = 1
        with self.assertRaisesRegex(InputError, "vacant"):
            run_scenario(case, layout="Near slot")

    def test_cross_aisle_changes_the_decision(self):
        case = crossing()
        self.assertEqual(run_scenario(case)["walk_m"], 48)
        plan = run_scenario(case, {"kind": "batch", "route": "exact"}, layout="Rear crossover")
        self.assertEqual(plan["walk_m"], 28)
        # Batch sorting takes four more seconds.
        self.assertEqual(plan["finish_s"], [38])
        self.assertEqual(plan["late"], [])
        case["layouts"]["Rear crossover"]["locations"] = dict(a="X", b="Y")
        shallow = run_scenario(case, layout="Rear crossover")
        self.assertEqual(shallow["walk_m"], 16)

    def test_one_way_and_inaccessible_location(self):
        case = crossing()
        case["layouts"]["Front only"]["network"]["edges"][0].append("one_way")
        with self.assertRaisesRegex(InputError, "route"):
            run_scenario(case)

    def test_enforce_all_cart_limits(self):
        case = crossing()
        order = case["orders"][0]
        a, b = order["lines"]
        a.update(weight_g=3, volume_ml=7, family="Red")
        b.update(weight_g=2, volume_ml=5, family="Blue")
        order["lines"] = [a]
        case["orders"].append(dict(id="N", due_s=80, lines=[b]))
        for cart in [
            dict(weight_g=4),
            dict(volume_ml=11),
            dict(max_picks=1),
            dict(max_orders=1),
            dict(incompatible=[["Red", "Blue"]]),
        ]:
            with self.subTest(cart=cart):
                case["cart"] = cart
                self.assertEqual(len(run_scenario(case, "batch")["trips"]), 2)
        case["cart"] = dict(weight_g=2)
        with self.assertRaisesRegex(InputError, "safe cart"):
            run_scenario(case, "cluster")

    def test_exclusive_edges_block_only_the_conflicting_seconds(self):
        case = crossing()
        case["orders"][0]["lines"] = [{"sku": "a", "qty": 1}]
        case["orders"].append(dict(id="N", due_s=60, lines=[dict(sku="a", qty=1)]))
        case["pickers"] = 2
        self.assertEqual(run_scenario(case)["finish_s"], [24, 24])
        case["exclusive_aisles"] = True
        shared = run_scenario(case)
        self.assertGreater(shared["finish_s"][1], 24)
        self.assertGreater(shared["blocked_s"], 0)
        self.assertEqual(shared["labor_s"], 48 + shared["blocked_s"])

    def test_seeded_and_frequency_storage_keep_valid_slots(self):
        case = from_packet(packet())
        raw = case["layouts"]["Current"]
        raw.update(storage="random", seed=7)
        first = run_scenario(case)
        self.assertEqual(first, run_scenario(case))
        self.assertEqual(sorted(raw["locations"].values()), sorted(first["locations"].values()))
        raw["seed"] += 1
        self.assertNotEqual(first["locations"], run_scenario(case)["locations"])
        raw["storage"] = "abc"
        case["orders"][0]["lines"].append(dict(sku="J1.2", qty=5))
        self.assertEqual(run_scenario(case)["locations"]["J1.2"], 1)

    def test_dynamic_storage_assigns_only_vacant_compatible_slots(self):
        from warehouse_sim.catalog import sample

        case = sample("stock")
        raw = case["layouts"]["Bench"]
        raw.update(
            storage="chaotic",
            seed=5,
            pools={"Clip": "safe"},
            bins=[
                {"location": 13, "pool": "safe"},
                {"location": 5, "pool": "safe"},
                {"location": 1, "pool": "other"},
                {"location": 4, "pool": "safe", "closed": True},
            ],
            moves=[{"at_s": 240, "sku": "Clip", "labor_s": 7}],
        )
        r = run_scenario(case)
        self.assertEqual(r["finish_s"], [314])
        self.assertEqual(r["labor_s"], 21)
        self.assertEqual(r["storage"]["moves"][0]["location"], 5)
        self.assertEqual(r["storage"]["closed_slots"], 1)
        self.assertEqual(r["storage"]["free_slots"], 2)
        self.assertEqual(r, run_scenario(case))
        for dest in (1, 4, 33):
            raw["moves"][0]["location"] = dest
            with self.assertRaisesRegex(InputError, "compatible"):
                run_scenario(case)

    def test_mid_trip_relocation_triggers_an_actual_repick(self):
        from warehouse_sim.catalog import sample

        case = sample("stock")
        raw = case["layouts"]["Bench"]
        raw["moves"] = [{"at_s": 310, "sku": "Clip", "location": 5, "labor_s": 4}]
        r = run_scenario(case)
        self.assertEqual(r["jobs"][0]["failed_s"], 330)
        self.assertEqual(r["finish_s"], [344])
        self.assertEqual(r["stock"]["lots"][0]["issued"], 16)
        self.assertEqual(r["trips"][0]["relocated"], {"K": ["Clip"]})
        self.assertEqual(r["walk_m"], 36)

    def test_overlap_uses_physical_segments_despite_later_slot_moves(self):
        from warehouse_sim.catalog import sample

        case = sample("rush")
        case["exclusive_aisles"] = True
        case["pickers"] = 2
        raw = case["layouts"]["Current"]
        raw["moves"] = [{"at_s": 4, "sku": "J3.2", "location": 7, "labor_s": 2}]
        runs = run_scenario(case)
        used = {}
        for t in runs["trips"]:
            for leg in t["route"]["legs"]:
                edge = tuple(sorted([leg["origin"], leg["target"]]))
                self.assertFalse(edge[0] < 7 < edge[1])
                a, b = leg["depart_s"], leg["arrive_s"]
                self.assertTrue(all(a >= y or b <= x for x, y in used.get(edge, [])))
                used.setdefault(edge, []).append((a, b))
