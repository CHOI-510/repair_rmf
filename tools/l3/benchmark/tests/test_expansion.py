import tempfile
import unittest
from pathlib import Path

from benchmark import normalize, summarize
from collect import ClockEpoch
from report import generate
from scenarios import backend_order, blocker
from test_benchmark import event


class ExpansionTest(unittest.TestCase):
    def test_counterbalanced_order_and_capabilities(self):
        self.assertEqual(backend_order("both", 4), ["fsm", "rmf", "rmf", "fsm"] * 2)
        self.assertIsNone(blocker("S03", "fsm"))
        self.assertIsNotNone(blocker("S03", "rmf"))
        self.assertIsNotNone(blocker("S07", "fsm"))
        self.assertIsNotNone(blocker("S06", "rmf"))

    def test_epoch_increases_only_on_reset(self):
        epoch = ClockEpoch()
        self.assertEqual([epoch.update(value) for value in [2, 2, 3, 0, 0, 5, 2]], [0, 0, 0, 1, 1, 1, 2])

    def test_action_and_sampled_distance(self):
        rows = [event("request", 0), event("action_start", .05, goal_uuid="g"),
                event("pose_sample", .1, x=0, y=0, frame_id="map"),
                event("pose_sample", .3, x=1, y=0, frame_id="map"),
                event("action_terminal", .35, goal_uuid="g"),
                event("terminal", .4, status="success", goal_uuid="g")]
        summary = summarize(normalize(rows)["run"])
        self.assertAlmostEqual(summary["metrics"]["action_execution_s"]["mean"], .3)
        self.assertEqual(summary["robots"]["r1"]["path_distance"], 1)
        self.assertIsNone(summary["robots"]["r1"]["tasks"])
        rows[3]["frame_id"] = "odom"
        self.assertIsNone(summarize(normalize(rows)["run"])["robots"]["r1"]["path_distance"])

    def test_report_isolates_preliminary_and_final(self):
        rows = [event("request"), event("request", run_id="final", backend="rmf", measurement_stage="final")]
        runs = [summarize(events) for events in normalize(rows).values()]
        with tempfile.TemporaryDirectory() as tmp:
            generate(runs, "measured", Path(tmp))
            report = (Path(tmp) / "REPORT.md").read_text()
            self.assertIn("· FINAL", report)
            self.assertIn("· PRELIMINARY", report)
            self.assertNotIn("| requests | 1 | 1 |", report)
        with self.assertRaises(ValueError):
            normalize([event("request", evidence_type="fixture", measurement_stage="final")])
