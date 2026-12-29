import io
import json
import subprocess
import sys
import unittest

from warehouse_sim import InputError
from tests.test_packet import ROOT


class CallerTests(unittest.TestCase):
    def test_source_and_portable_application_preserve_exact_legal_files(self):
        from hashlib import sha256
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        from zipfile import ZipFile

        from tools.package import NAME, build

        license_text = (ROOT / "LICENSE").read_bytes()
        self.assertEqual(
            sha256(license_text).hexdigest(),
            "cfc7749b96f63bd31c3c42b5c471bf756814053e847c10f3eb003417bc523d30",
        )
        notice = (ROOT / "NOTICE").read_bytes()
        self.assertIn(b"Copyright 2026 Echo-Scorpion", notice)
        with TemporaryDirectory() as tmp, patch("builtins.print"):
            build(Path(tmp))
            for suffix, prefix in ((".zip", NAME + "/"), (".pyz", "")):
                with self.subTest(suffix=suffix), ZipFile(Path(tmp, NAME + suffix)) as archive:
                    self.assertEqual(archive.read(prefix + "LICENSE"), license_text)
                    self.assertEqual(archive.read(prefix + "NOTICE"), notice)

    def test_mismatched_application_is_rejected_even_with_new_digests(self):
        from hashlib import sha256
        from pathlib import Path
        from tempfile import TemporaryDirectory
        from unittest.mock import patch
        from zipfile import ZipFile

        from tools.check_package import check
        from tools.package import NAME, archive, build

        with TemporaryDirectory(prefix="kit drift ") as directory:
            folder = Path(directory)
            with patch("builtins.print"):
                build(folder)
            app = folder / (NAME + ".pyz")
            with ZipFile(app) as bundle:
                entries = {key: bundle.read(key) for key in bundle.namelist()}
            entries["warehouse_sim/web/planner.js"] = b"// older draft"
            archive(app, entries)
            manifest = folder / "SHA256SUMS.txt"
            manifest.write_text(
                "".join(
                    f"{sha256(p.read_bytes()).hexdigest()}  {p.name}\n"
                    for p in (app, folder / (NAME + ".zip"))
                ),
                encoding="ascii",
            )
            # Neither a mismatched app nor another round of tests should start.
            with patch("tools.check_package.execute", side_effect=AssertionError("Stale build")):
                with self.assertRaisesRegex(ValueError, "planner.js"):
                    check(folder)

    def test_documented_demo_through_cli(self):
        r = subprocess.run(
            [sys.executable, "-m", "warehouse_sim", "demo"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(r.returncode, 0, r.stderr)
        proof = json.loads(r.stdout)
        self.assertEqual(proof["decision"], "meets modeled limits")
        self.assertEqual(proof["stress"]["worst_labor_s"], 154)
        self.assertEqual(proof["stress"]["worst_starvation_s"], 6)
        self.assertEqual(proof["delta"]["walk_m"], -48)

    def test_trial_import_matches_blocks_without_creating_observations(self):
        from warehouse_sim.trials import analyze_trials, template

        raw = template() + (
            "A,current,1,mix1,8,20,170,176,156,20,0,128,1,0,6,1,1\n"
            "A,candidate,2,mix1,8,19,150,152,130,22,0,80,0,0,4,1,1\n"
            "B,candidate,1,mix2,4,12,50,60,50,8,2,40,1,0,5,0,0\n"
            "B,current,2,mix2,4,15,70,72,60,12,0,50,0,0,0,0,0\n"
        )
        r = analyze_trials(io.StringIO(raw))
        self.assertEqual(r["basis"], "reported")
        self.assertEqual(r["paired_blocks"], 2)
        self.assertEqual(r["paired_deltas"]["labor_s"]["mean"], -18)
        self.assertEqual(r["paired_deltas"]["starvation_s"]["mean"], 1.5)
        self.assertEqual(r["order_balance"], {"current_first": 1, "candidate_first": 1})
        self.assertEqual(r["blocks"][0]["current"]["correct_per_labor_hour"], 163.636)
        for changed in [
            raw.replace("mix2", "other", 1),
            raw.replace("150,152", "155,152"),
            raw.replace(",4,1,1", ",4,1,0"),
            template(),
        ]:
            with self.assertRaises(InputError):
                analyze_trials(io.StringIO(changed))

    def test_every_shipped_scenario_and_reporting_fixture(self):
        from warehouse_sim import run_scenario, review_handoffs
        from warehouse_sim.catalog import sample, SAMPLES

        for name in SAMPLES:
            with self.subTest(sample=name):
                case = sample(name)
                for layout in case["layouts"]:
                    for policy in ["individual", "cluster", "batch"]:
                        r = run_scenario(case, policy, layout=layout)
                        self.assertEqual(r["status"], "simulated")
                        self.assertEqual(len(r["finish_s"]), len(case["orders"]))
        self.assertEqual(review_handoffs(sample("stock"), sample("handoffs"))["confirmed"], ["K"])
