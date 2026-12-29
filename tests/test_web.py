"""The real local web boundary. Tests do not write planner state to disk."""

import json
from http.client import HTTPConnection
from threading import Thread
import unittest

from warehouse_sim.catalog import sample


class HttpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from warehouse_sim.server import create_server

        cls.server = create_server(0)
        cls.port = cls.server.server_address[1]
        cls.worker = Thread(target=cls.server.serve_forever, daemon=True)
        cls.worker.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()
        cls.worker.join(3)

    def call(self, path, data=None, extra=None):
        connection = HTTPConnection("127.0.0.1", self.port, timeout=30)
        headers = {"Content-Type": "application/json", **(extra or {})}
        connection.request(
            "POST" if data is not None else "GET",
            path,
            json.dumps(data).encode() if data is not None else None,
            headers,
        )
        response = connection.getresponse()
        raw = response.read()
        connection.close()
        return response.status, raw

    def test_page_and_comparison(self):
        self.assertIn(b"Kit readiness", self.call("/")[1])
        case = json.loads(self.call("/api/samples")[1])["eight"]
        status, raw = self.call(
            "/api/compare",
            {
                "scenario": case,
                "plans": [
                    {"policy": "individual"},
                    {
                        "policy": {"kind": "protected", "protect": 2, "max_orders": 2},
                        "layout": "Near slot",
                    },
                ],
            },
        )
        self.assertEqual(status, 200, raw[:300])
        self.assertEqual([r["labor_s"] for r in json.loads(raw)["runs"]], [176, 152])

    def test_failure_and_recovery(self):
        case = sample("eight")
        case["orders"][1]["id"] = "J1"
        query = {"scenario": case, "plans": [{"policy": "individual"}, {"policy": "batch"}]}
        self.assertEqual(self.call("/api/compare", query)[0], 400)
        query["scenario"] = sample("eight")
        self.assertEqual(self.call("/api/compare", query)[0], 200)

    def test_only_public_assets_and_same_origin(self):
        for path in ("/README.md", "/.venv/", "/warehouse_sim/engine.py", "/unknown"):
            self.assertEqual(self.call(path)[0], 404)
        self.assertEqual(
            self.call("/api/compare", {}, {"Origin": "http://unrelated.invalid"})[0], 403
        )

    def test_rejected_post_returns_a_readable_error_and_leaves_planner_available(self):
        # Some Windows sockets abort the response if a request is closed mid-body.
        payload = {"raw": "fictional entry " * 1500}
        for headers, expected in [
            ({"Content-Type": "text/plain"}, 415),
            ({"Origin": "http://unrelated.invalid"}, 403),
        ]:
            for _ in range(3):
                status, response = self.call("/api/parse", payload, headers)
                self.assertEqual(status, expected)
                self.assertTrue(json.loads(response)["error"])
        self.assertEqual(self.call("/api/parse", {"raw": "{}"}), (200, b"{}"))

    def test_json_import_rejects_lossy_json(self):
        for raw in [
            '{"a": 2, "a": 1}',
            '{"n": 9007199254740993}',
            '{"n": NaN}',
            '{"qty": 1.0}',
            "[]",
        ]:
            self.assertEqual(self.call("/api/parse", {"raw": raw})[0], 400)
        self.assertEqual(
            json.loads(self.call("/api/parse", {"raw": '{"name":"kit"}'})[1]), {"name": "kit"}
        )

    def test_converted_units_must_remain_exact_in_the_browser(self):
        from warehouse_sim import run_scenario

        case = sample("stock")
        # Both inputs fit individually. Their product cannot round-trip through JS.
        case["supply"]["pack_sizes"]["Clip"]["box"] = 3
        case["supply"]["events"][0]["qty"] = 3002399751580331
        self.assertEqual(run_scenario(case)["stock"]["lots"][0]["received"], 9007199254740993)
        query = {"scenario": case, "plans": [{"policy": "individual"}, {"policy": "cluster"}]}
        status, response = self.call("/api/compare", query)
        self.assertEqual(status, 400)
        self.assertIn("exact range", json.loads(response)["error"])
        query["scenario"] = sample("stock")
        self.assertEqual(self.call("/api/compare", query)[0], 200)

    def test_assets_exist(self):
        for path in ("/planner.js", "/planner.css", "/mark.svg", "/charts.js", "/editor.js"):
            self.assertEqual(self.call(path)[0], 200, path)

    def test_late_solver_preserves_checked_disrupted_schedule(self):
        from unittest.mock import patch
        from subprocess import TimeoutExpired

        with (
            patch("warehouse_sim.solver_budget.find_spec", return_value=True),
            patch("warehouse_sim.solver_budget.run", side_effect=TimeoutExpired("solver", 8)),
        ):
            code, raw = self.call(
                "/api/sequence",
                {
                    "scenario": sample("eight"),
                    "policy": "individual",
                    "disruption": {"trip": 1, "delay_s": 2},
                },
            )
            self.assertEqual(code, 200)
            report = json.loads(raw)
            self.assertEqual(report["method"], "fallback")
            self.assertIn("limit", report["status"])
            self.assertEqual(report["plan"]["finish_s"][0], 24)
            self.assertEqual(report["plan"]["labor_s"], 178)
            code, raw = self.call(
                "/api/compare",
                {
                    "scenario": sample("crossing"),
                    "plans": [
                        {"policy": "individual"},
                        {
                            "layout": "Rear crossover",
                            "policy": {"kind": "individual", "route": "ortools"},
                        },
                    ],
                },
            )
            self.assertEqual(code, 200)
            plan = json.loads(raw)["runs"][1]
            self.assertEqual(plan["walk_m"], 28)
            self.assertIn("limit", plan["trips"][0]["route"]["status"])

    def test_imported_study_cannot_masquerade_as_observations(self):
        from warehouse_sim.study import replay

        with self.assertRaisesRegex(ValueError, "modeled"):
            replay({"schema": "warehouse.study.v1", "basis": "reported"})

    def test_replaying_study_ignores_untrusted_results(self):
        from warehouse_sim.study import replay

        study = dict(
            schema="warehouse.study.v1",
            scenario=sample("eight"),
            plans=[{"policy": "individual"}, {"policy": "batch"}],
            result={"labor_s": 0},
        )
        self.assertEqual(replay(study)["runs"][1]["labor_s"], 100)
        study["plans"].pop()
        with self.assertRaisesRegex(ValueError, "two plans"):
            replay(study)
