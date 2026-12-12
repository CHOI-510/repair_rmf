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
