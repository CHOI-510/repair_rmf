import csv
import json
import tempfile
import unittest
from pathlib import Path

from benchmark import normalize, read, summarize
from import_history import import_console
from report import compare, generate


def event(kind, timestamp=0, **updates):
    return dict(schema_version=1, run_id="run", scenario_id="S01", backend="fsm",
                environment="fake", evidence_type="fake_e2e", source_sha="test",
                config_id="c", robot_count=1, robot_id="r1", task_id="t1",
                event_type=kind, timestamp=timestamp, clock_type="monotonic") | updates


def summary(*events):
    return summarize(normalize(events)["run"])


class BenchmarkTest(unittest.TestCase):
    def test_formats_and_mapping(self):
        rows = [event("request"), event("terminal", 2, status="success")]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "a.json").write_text(json.dumps({"events": rows}))
            (root / "a.jsonl").write_text("\n".join(map(json.dumps, rows)))
            with (root / "a.csv").open("w") as stream:
                writer = csv.DictWriter(stream, fieldnames=list(rows[-1]))
                writer.writeheader()
                writer.writerows(rows)
            for p in root.iterdir():
                self.assertEqual(normalize(read(p)), normalize(rows))
            (root / "mapped.json").write_text('[{"kind":"done","status":"ok"}]')
            mapped = read(root / "mapped.json", {"fields": {"kind":"event_type"},
                          "defaults": event("request"), "values": {"event_type":{"done":"terminal"},
                          "status":{"ok":"success"}}})
            self.assertEqual(summary(*mapped)["diagnostics"], {"orphan_task": 1})

    def test_missing_and_conflicting(self):
        with self.assertRaisesRegex(ValueError, "missing timestamp"):
            normalize([event("request", None)])
        with self.assertRaisesRegex(ValueError, "requires task_id"):
            normalize([event("request", task_id=None)])
        with self.assertRaisesRegex(ValueError, "conflicting event"):
            normalize([event("request", event_id="same"), event("request", 2, event_id="same")])

    def test_duplicate_out_of_order_and_late_result(self):
        request = event("request")
        terminal = event("terminal", 5, status="success")
        metrics = summary(terminal, request, request, event("start", 2), terminal)["metrics"]
        self.assertEqual(metrics["requests"], 1)
        self.assertEqual(metrics["execution_s"]["mean"], 3)
        self.assertEqual(metrics["completion_s"]["mean"], 5)

    def test_multiple_tasks_and_shared_region(self):
        edits = {"robot_count": 2}
        rows = [event("request", **edits), event("assigned", 1, **edits),
                event("request", task_id="t2", **edits),
                event("assigned", 1, task_id="t2", **edits),
                event("request", task_id="t3", robot_id="r2", **edits),
                event("assigned", 1, task_id="t3", robot_id="r2", **edits),
                event("zone_lock", 1, zone="shared", **edits),
                event("zone_lock", 2, zone="shared", robot_id="r2", **edits)]
        run = summary(*rows)
        self.assertEqual(run["robots"]["r1"]["tasks"], 2)
        self.assertEqual(run["robots"]["r2"]["tasks"], 1)
        self.assertEqual(run["metrics"]["distribution_stddev"], 0.5)
        self.assertEqual(run["metrics"]["zone_locks"], 2)
        self.assertIsNone(run["metrics"]["minimum_robot_distance"])

    def test_outcomes(self):
        rows = [event("request", task_id=str(i)) for i in range(5)]
        rows.extend(event("terminal", 2, task_id=str(i), status=status)
                    for i, status in enumerate(("success", "failure", "timeout", "canceled")))
        rows.extend([event("cancel_requested", 1, task_id="3"), event("stop_confirmed", 1.5, task_id="3")])
        metrics = summary(*rows)["metrics"]
        self.assertEqual([metrics[k] for k in ("failure", "timeout", "canceled", "unfinished")], [1]*4)
        self.assertEqual(metrics["success_rate"], 0.2)
        self.assertIsNone(metrics["makespan_s"])
        self.assertEqual(metrics["cancel_to_stop_s"]["mean"], 0.5)

    def test_clock_reset_and_mixed_types(self):
        for change in ({"clock_epoch": 1}, {"clock_type": "ros_sim"}):
            run = summary(event("request"), event("terminal", 2, status="success", **change))
            self.assertIsNone(run["metrics"]["completion_s"]["mean"])
            self.assertEqual(run["metrics"]["success_rate"], 1)
        rows = [event("request"), event("terminal", 2, status="success"),
                event("request", clock_type="ros_sim", task_id="t2"),
                event("terminal", 2, clock_type="ros_sim", task_id="t2", status="success")]
        self.assertIsNone(summary(*rows)["metrics"]["completion_s"]["mean"])

    def test_missing_coverage_and_zero_baseline(self):
        fsm = summary(event("request"), event("terminal", 2, status="failure"))
        rmf = summarize(normalize([event("request", backend="rmf"),
                                   event("terminal", 2, backend="rmf", status="success")])["run"])
        row = next(r for r in compare([fsm, rmf]) if r["metric"] == "success_rate")
        self.assertIsNone(row["percent"])
        self.assertEqual(row["delta"], 1)
        self.assertIsNone(fsm["metrics"]["collisions"])
        self.assertEqual(summary(event("coverage", covers=["collision"]))["metrics"]["collisions"], 0)

    def test_fault_timings_and_sample_coverage(self):
        metrics = summary(event("fault", 1, fault_id="f"), event("fault_detected", 2, fault_id="f"),
                          event("recovered", 5, fault_id="f"), event("request", 6, after_fault=True),
                          event("terminal", 7, status="success"),
                          event("robot_summary", 7, path_distance=3, wait_duration=0))["metrics"]
        self.assertEqual(metrics["fault_detection_s"]["mean"], 1)
        self.assertEqual(metrics["recovery_s"]["mean"], 3)
        self.assertEqual(metrics["post_fault_success_rate"], 1)

    def test_empty(self):
        self.assertEqual(normalize([]), {})
        with tempfile.TemporaryDirectory() as tmp:
            generate([], "measured", Path(tmp))
            self.assertIn("실행 없음", (Path(tmp) / "REPORT.md").read_text())

    def test_evidence_separation_and_output(self):
        rows = [event("request"), event("request", run_id="i", evidence_type="isaac", environment="isaac"),
                event("request", run_id="d", evidence_type="fixture")]
        runs = [summarize(events) for events in normalize(rows).values()]
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            generate(runs, "measured", root)
            metrics = json.loads((root / "metrics.json").read_text())
            self.assertEqual(metrics["excluded"], 1)
            self.assertEqual({r["environment"] for r in metrics["comparisons"]}, {"fake", "isaac"})
            self.assertFalse(any("FIXTURE" in p.read_text() for p in root.glob("*.svg")))
            self.assertTrue((root / "comparison.csv").is_file())
            generate(runs, "fixture", root / "demo")
            self.assertIn("FIXTURE", next((root / "demo").glob("*.svg")).read_text())

    def test_timeout_with_late_backend_result(self):
        metrics = summary(event("run_start", 1), event("request", 2),
                          event("terminal", 4, status="timeout"),
                          event("late_backend_result", 5, status="success"))["metrics"]
        self.assertEqual(metrics["timeout"], 1)
        self.assertEqual(metrics["success"], 0)
        self.assertEqual(metrics["readiness_s"], 1)

    def test_existing_output_cannot_mix_evidence(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            generate([], "fixture", root)
            with self.assertRaisesRegex(ValueError, "must be empty"):
                generate([], "measured", root)

    def test_history_does_not_invent_duration(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "console.log"
            path.write_text("PASS rmf move charge_B: pose=sample\nFAIL rmf some other line\n")
            events = import_console(path, "old", "unknown")
            self.assertIsNone(events[0]["timestamp"])
            result = summarize(normalize(events)["old-rmf"])
            self.assertEqual(result["verifications"][0]["check"], "move charge_B")
            self.assertIsNone(result["metrics"]["completion_s"]["mean"])


if __name__ == "__main__":
    unittest.main()
