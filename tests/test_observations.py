"""Fictional reports exercising the optional field timing format."""

from io import StringIO
from unittest import TestCase

from warehouse_sim.trials import analyze_trials
from warehouse_sim.validation import InputError


def observed():
    from warehouse_sim.observations import EVENT_HEADER

    rows = EVENT_HEADER + "\n"
    for method, seq in [("current", 1), ("candidate", 2)]:
        for entry in [
            "A,1,-,release,0,0,18,1",
            ",1,w1,travel,0,5,5,",
            "A,1,w1,pick,5,7,,",
            ",1,w1,travel,7,12,5,",
            "A,1,w1,check,12,14,,",
            "A,1,w1,deliver,14,16,,",
            "A,1,line,starved,10,16,,",
        ]:
            rows += f"B1,{method},{seq},lot1,{entry}\n"
    return rows


class EventSheetTests(TestCase):
    def test_a_report_cannot_charge_a_job_for_starvation_before_its_release(self):
        data = observed()
        for method, sequence in (("current", 1), ("candidate", 2)):
            for event in [
                "B,2,-,release,16,16,25,0",
                "B,2,w1,pick,16,18,,",
                "B,2,w1,check,18,19,,",
                "B,2,w1,deliver,19,20,,",
                "B,2,line2,starved,16,20,,",
            ]:
                data += f"B1,{method},{sequence},lot1,{event}\n"
        report = analyze_trials(StringIO(data))
        self.assertEqual(report["blocks"][0]["current"]["starvation_s"], 10)
        with self.assertRaisesRegex(InputError, "before release"):
            analyze_trials(StringIO(data.replace("line2,starved,16", "line2,starved,14")))

    def test_reported_timing_records_and_a_failed_first_check(self):
        data = (
            observed()
            .replace(
                "B1,candidate,2,lot1,A,1,w1,check,12,14,,",
                "B1,candidate,2,lot1,A,1,w1,failed_check,12,14,,\n"
                "B1,candidate,2,lot1,A,1,w1,correct,14,18,,\n"
                "B1,candidate,2,lot1,A,1,w1,check,18,20,,",
            )
            .replace(
                "candidate,2,lot1,A,1,w1,deliver,14,16", "candidate,2,lot1,A,1,w1,deliver,20,22"
            )
        )
        data = data.replace(
            "candidate,2,lot1,A,1,line,starved,10,16", "candidate,2,lot1,A,1,line,starved,10,22"
        )
        r = analyze_trials(StringIO(data))
        self.assertEqual(r["basis"], "reported")
        self.assertEqual(r["blocks"][0]["candidate"]["walk_m"], 10)
        self.assertEqual(r["blocks"][0]["candidate"]["last_checked_s"], 20)
        self.assertEqual(r["blocks"][0]["delta"]["labor_s"], 6)
        self.assertEqual(r["blocks"][0]["delta"]["urgent_late"], 1)
        self.assertEqual(r["blocks"][0]["delta"]["starvation_s"], 6)
        self.assertEqual(r["blocks"][0]["delta"]["corrections"], 1)
        self.assertEqual(r["timings"][1]["people"], {"w1": 22})

    def test_bad_history_cannot_suggest_a_gain(self):
        for before, after in [
            ("check,12,14", "failed_check,12,14"),
            ("check,12,14", "check,11,14"),
            ("check,12,14", "check,17,18"),
            ("deliver,14,16", "pick,14,16"),
            ("pick,5,7", "sort,5,7"),
            ("release,0,0,18,1", "release,0,0,19,1"),
            ("travel,7,12,5", "travel,7,12,"),
            ("starved,10,16", "starved,10,17"),
        ]:
            with self.subTest(before=before, after=after):
                with self.assertRaises(InputError):
                    analyze_trials(StringIO(observed().replace(before, after, 1)))
