import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def packet(case="01-eight-orders"):
    return json.loads((ROOT / "examples" / case / "input.json").read_text())


class PacketTests(unittest.TestCase):
    def test_shortest_trip_costs_two_extra_missed_kits(self):
        process = subprocess.run(
            [sys.executable, "app.py", "examples/01-eight-orders"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(process.returncode, 0, process.stderr)
        result = json.loads(process.stdout)
        self.assertEqual(result["fastest"], ["batch"])
        self.assertEqual(result["methods"]["batch"]["late"], ["J1", "J2", "J3"])
        self.assertEqual(result["methods"]["individual"]["late"], ["J8"])

    def test_two_orders_share_farthest_bin(self):
        from warehouse_sim import compare, simulate

        data = packet()
        data["orders"] = [
            {"id": "X", "picks_m": [7], "due_s": 24},
            {"id": "Y", "picks_m": [7], "due_s": 26},
        ]
        # Walk 14 once, handle both picks at 4 each, then two checks at 2.
        expected = dict(walk_m=14, finish_s=[24, 26], elapsed_s=26, late=[])
        self.assertEqual(simulate(data, "cluster"), expected)
        self.assertEqual(compare(data)["fastest"], ["cluster", "batch"])
        data["orders"][0]["due_s"] = 23
        self.assertEqual(simulate(data, "cluster"), dict(expected, late=["X"]))

    def test_invalid_shape_is_diagnostic_and_no_stdout(self):
        with tempfile.TemporaryDirectory(prefix="empty case ") as folder:
            f = Path(folder) / "input.json"
            for raw in ['{"orders":[]}', '{"check_s":1,"check_s":5}', "null", "{"]:
                with self.subTest(raw=raw):
                    f.write_text(raw)
                    r = subprocess.run(
                        [sys.executable, "app.py", folder],
                        cwd=ROOT,
                        capture_output=True,
                        check=False,
                    )
                    self.assertNotEqual(r.returncode, 0)
                    self.assertTrue(r.stderr)
                    self.assertEqual(r.stdout, b"")
                    self.assertEqual(f.read_text(), raw)
