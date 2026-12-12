import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from assets import load_graph, load_map
from events import Monitor, load_recording, task_update
from input_formats import benchmark, evidence_event

ROOT = Path(__file__).resolve().parents[1]


class MonitorTests(unittest.TestCase):
    def test_fixture_transitions_and_duplicate(self):
        events = load_recording(ROOT / "fixtures/demo.jsonl")
        monitor = Monitor("fixture", events)
        start = monitor.snapshot(100)
        self.assertEqual([r["availability"] for r in start["robots"]], ["FRESH", "FRESH"])
        self.assertEqual(len(start["task"]), 3)
        state = monitor.snapshot(104)
        self.assertEqual(state["robots"][1]["availability"], "STALE")
        self.assertEqual(state["robots"][1]["state"], "WAITING")
        self.assertEqual(state["traffic"][0]["status"], "YIELDING")
        self.assertEqual(state["lanes"][0]["closed"], [1])
        self.assertEqual(state["zone"][0]["status"], "RESERVED")
        self.assertEqual(state["robots"][0]["plan"]["detail"], "우회")
        self.assertNotEqual(state["robots"][0]["trail"][0], state["robots"][0]["plan"]["points"])
        self.assertEqual(sum(e["type"] == "task" and e["key"] == "001" for e in state["events"]), 1)
        state = monitor.snapshot(112)
        self.assertEqual(state["robots"][1]["availability"], "OFFLINE")
        self.assertEqual(state["zone"][0]["status"], "LOCKED")
        self.assertEqual(state["task"][0]["details"][0]["name"], "perform_action · lift")
        state = monitor.snapshot(115)
        self.assertEqual(state["robots"][1]["availability"], "FRESH")
        self.assertTrue(state["replay_complete"])
        self.assertEqual({t["status"] for t in state["task"]}, {"completed", "failed", "canceled"})

    def test_task_import_preserves_assignment_and_unknown(self):
        state = {"booking": {"id": "job"}, "assigned_to": {"name": "robot2"},
                 "status": "undocumented", "active": 1,
                 "phases": {"1": {"category": "action", "events": {
                     "2": {"name": "Lift", "status": "underway"},
                 }}}}
        event = task_update(state, "req")
        self.assertEqual(event["status"], "UNKNOWN")
        self.assertEqual(event["phase"], "action")
        self.assertEqual(event["details"][0]["name"], "Lift")
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "task.json"
            path.write_text(json.dumps({"events": [{"timestamp": 100, "request_id": "req",
                                                     "rmf_state": state}]}))
            replay = Monitor("replay", load_recording(path))
            task = replay.snapshot(20)["task"][0]
        self.assertEqual((task["request_id"], task["rmf_id"], task["robot"]), ("req", "job", "robot2"))

    def test_pose_late_packet_and_gap(self):
        monitor = Monitor("live-fake")
        for i, at in enumerate([1, 2, 1.5, 10]):
            monitor.apply({"type": "pose", "id": str(i), "key": "robot1",
                           "x": i, "y": 0, "level": "L1", "at": at})
        robot = monitor.snapshot(10)["robots"][0]
        self.assertEqual(robot["trail"], [[[3, 0, "L1"]]])
        self.assertEqual(robot["state"], "UNKNOWN")

    def test_map_and_graph(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            (path / "map.pgm").write_bytes(b"P5\n# comment\n2 1\n255\n\x0a\xff")
            (path / "map.yaml").write_text("image: map.pgm\nresolution: 0.05\norigin: [-1, 2, 0.3]")
            info, png = load_map(path / "map.yaml")
            self.assertEqual(info, {"width": 2, "height": 1, "resolution": 0.05,
                                    "origin": [-1., 2., .3]})
            self.assertTrue(png.startswith(b"\x89PNG"))
        graph = load_graph(ROOT / "fixtures/demo.graph.yaml")
        self.assertEqual(graph["levels"]["L1"]["lanes"][1]["id"], 1)

    def test_clock_reset_late_task_and_missing_pose(self):
        monitor = Monitor("live-fake", robots=["north/robot"])
        def apply(kind, at, **fields):
            monitor.apply(dict(fields, type=kind, id=f"{kind}:{at}", key="north/robot", at=at))
        apply("pose", 1, x=2, y=0, yaw=0, level="L1")
        apply("robot", 1, status="IDLE")
        apply("pose_health", 2, status="CLOCK_RESET")
        robot = monitor.snapshot(2)["robots"][0]
        self.assertEqual((robot["availability"], robot["state"], robot["trail"]), ("STALE", "UNKNOWN", []))
        apply("pose", 3, x=3, y=0, yaw=0, level="L1")
        self.assertEqual(monitor.snapshot(3)["robots"][0]["trail"], [[[3, 0, "L1"]]])
        apply("task", 4, status="completed")
        apply("task", 5, status="queued")
        self.assertEqual(monitor.snapshot(5)["task"][0]["status"], "completed")
        self.assertEqual(monitor.snapshot(30)["robots"][0]["state"], "UNKNOWN")

    def test_wrapped_schema_and_evidence_reordering(self):
        normalized = task_update({"type":"task_state_update", "data": {
            "booking": {"id":"booking"}, "assigned_to": {"name":"robot1"}, "status":"queued"
        }})
        self.assertEqual((normalized["status"], normalized["robot"]), ("queued", "robot1"))
        monitor = Monitor("live-fake")
        row = dict(schema_version=1, run_id="run", zone_id="lift", clock_type="ros_sim",
                   clock_epoch=1, timestamp=4, event_type="zone_unlock")
        monitor.apply(evidence_event(row, 10))
        monitor.apply(evidence_event(dict(row, timestamp=9, clock_epoch=0, event_type="zone_lock"), 11))
        self.assertEqual(monitor.snapshot(11)["zone"][0]["status"], "RELEASED")
        with self.assertRaises(ValueError):
            evidence_event(dict(row, schema_version=2), 12)
        with self.assertRaises(ValueError):
            evidence_event({"type": "pose", "key": "robot1", "id": "x"}, 12)

    def test_published_benchmark_shapes(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory)
            (path/"metrics.json").write_text('{"runs":[{"metadata":{"environment":"fake"},"metrics":{"success_rate":1}}]}')
            (path/"manifest.json").write_text('{"logs":{"location":"private"},"runs":[{"series":"smoke","outcome":"PASS"}]}')
            (path/"comparison.csv").write_text(
                "scenario_id,environment,evidence_type,metric,verdict,fsm_n,fsm_mean,rmf_n,rmf_mean\n"
                "S01,fake,fake_e2e,success_rate,observed,3,1,3,1\n"
            )
            imported = benchmark(path)
            self.assertEqual(imported["manifest"][0]["series"], "smoke")
            self.assertEqual(imported["comparison"][0]["rmf_mean"], "1")
            self.assertEqual(imported["runs"][0]["metrics"]["success_rate"], 1)
            self.assertNotIn("logs", benchmark(path/"manifest.json"))

    @unittest.skipUnless(os.environ.get("VIZ_HTTP_TEST"), "opt in to loopback socket test")
    def test_read_only_http_and_shutdown(self):
        with tempfile.TemporaryDirectory() as directory:
            result = Path(directory) / "metrics.json"
            metrics = {"mode": "fixture", "runs": [{"metadata": {"environment": "fake"},
                                                       "metrics": {"success_rate": None}}]}
            result.write_text(json.dumps(metrics))
            proc = subprocess.Popen([sys.executable, str(ROOT / "serve.py"), "--port", "0",
                                     "--benchmark", str(result)],
                                    stdout=subprocess.PIPE, text=True)
            try:
                base = proc.stdout.readline().strip().split()[-1]
                with urlopen(base + "/api/benchmark", timeout=3) as response:
                    self.assertEqual(json.load(response), metrics)
                with urlopen(base + "/api/state", timeout=3) as response:
                    self.assertEqual(json.load(response)["robots"][0]["availability"], "FRESH")
                for route, method, status in [("/api/state", "POST", 501), ("/AGENTS.md", "GET", 404)]:
                    with self.assertRaises(HTTPError) as error:
                        urlopen(Request(base + route, method=method), timeout=3)
                    self.assertEqual(error.exception.code, status)
            finally:
                proc.send_signal(2)
                try:
                    self.assertEqual(proc.wait(timeout=5), 0)
                finally:
                    if proc.poll() is None:
                        proc.kill()
                        proc.wait()
                    proc.stdout.close()


if __name__ == "__main__":
    unittest.main()
