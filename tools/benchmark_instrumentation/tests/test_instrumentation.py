import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tools" / "l3" / "benchmark"))

from benchmark import normalize, summarize
from report import generate
from tools.benchmark_instrumentation import (
    BenchmarkInstrumentation,
    ClockTracker,
    create_event,
)


def metadata(backend="fsm", run_id=None):
    return {
        "run_id": run_id or f"run-{backend}",
        "scenario_id": "S01",
        "backend": backend,
        "environment": "fake",
        "evidence_type": "fake_e2e",
        "source_sha": "test",
        "config_id": "test-config",
        "robot_count": 1,
        "measurement_stage": "preliminary",
    }


class ClockTests(unittest.TestCase):
    def test_ros_pause_reset_and_other_clocks_are_distinct(self):
        monotonic_values = iter((10.0, 11.0, 12.0, 13.0))
        wall_values = iter((100.0, 101.0, 102.0, 103.0))
        clock = ClockTracker(
            monotonic=lambda: next(monotonic_values),
            wall=lambda: next(wall_values),
        )

        paused_a = clock.snapshot(ros_time_s=5.0)
        paused_b = clock.snapshot(ros_time_s=5.0)
        reset = clock.snapshot(ros_time_s=1.0)
        monotonic = clock.snapshot()

        self.assertEqual([paused_a.clock_epoch, paused_b.clock_epoch, reset.clock_epoch], [0, 0, 1])
        self.assertEqual(paused_a.clock_type, "ros_sim")
        self.assertEqual(paused_a.timestamp, paused_a.ros_time_s)
        self.assertEqual(paused_a.monotonic_time_s, 10.0)
        self.assertEqual(paused_a.wall_time_s, 100.0)
        self.assertEqual(monotonic.clock_type, "monotonic")
        self.assertEqual(monotonic.timestamp, monotonic.monotonic_time_s)
        self.assertEqual(monotonic.clock_epoch, 0)

    def test_event_factory_uses_schema_v1_and_separate_clock_values(self):
        clock = ClockTracker(monotonic=lambda: 7.0, wall=lambda: 70.0)
        event = create_event(
            metadata(),
            "clock_sample",
            clock=clock.snapshot(ros_time_s=3.5),
        )
        self.assertEqual(event["schema_version"], 1)
        self.assertEqual(event["timestamp"], 3.5)
        self.assertEqual(event["clock_type"], "ros_sim")
        self.assertEqual(event["monotonic_time_s"], 7.0)
        self.assertEqual(event["wall_time_s"], 70.0)


class CorrelationTests(unittest.TestCase):
    def test_delayed_ids_resolve_without_inventing_missing_events(self):
        events = BenchmarkInstrumentation(metadata(), enabled=True)
        assigned = events.emit(
            "assigned",
            task_id="repair-task-1",
            booking_id="booking-1",
            robot_id="robot1",
        )
        self.assertNotIn("request_id", assigned)

        events.correlate(request_id="api-request-1", booking_id="booking-1")
        action = events.emit(
            "action_start",
            booking_id="booking-1",
            activity_id="activity-1",
            goal_uuid=bytes(range(16)),
            robot_id="robot1",
        )
        self.assertEqual(action["request_id"], "api-request-1")
        self.assertEqual(action["task_id"], "repair-task-1")
        self.assertEqual(action["backend_task_id"], "booking-1")
        self.assertEqual(action["goal_uuid"], bytes(range(16)).hex())
        self.assertEqual(
            events.correlation_for(goal_uuid=bytes(range(16)))["request_id"],
            "api-request-1",
        )

    def test_missing_task_id_is_rejected_without_fabricating_a_request(self):
        published = []
        events = BenchmarkInstrumentation(
            metadata(), enabled=True, publisher=published.append
        )
        with self.assertRaisesRegex(ValueError, "request requires task_id"):
            events.emit("request", request_id="api-request-1")
        self.assertEqual(published, [])

        terminal = events.emit(
            "terminal",
            task_id="repair-task-1",
            booking_id="booking-1",
            status="success",
        )
        self.assertEqual(terminal["event_type"], "terminal")
        self.assertEqual(len(published), 1)
        self.assertEqual(json.loads(published[0]), terminal)

    def test_one_terminal_and_late_conflicting_result_are_preserved(self):
        published = []
        events = BenchmarkInstrumentation(
            metadata(), enabled=True, publisher=published.append
        )
        terminal = events.emit(
            "terminal",
            request_id="request-1",
            task_id="task-1",
            booking_id="booking-1",
            status="timeout",
        )
        duplicate = events.emit(
            "terminal",
            request_id="request-1",
            task_id="task-1",
            booking_id="booking-1",
            status="timeout",
        )
        late = events.emit(
            "terminal",
            request_id="request-1",
            task_id="task-1",
            booking_id="booking-1",
            status="success",
        )

        self.assertIsNone(duplicate)
        self.assertEqual(terminal["event_type"], "terminal")
        self.assertEqual(late["event_type"], "late_backend_result")
        self.assertEqual(late["previous_terminal_status"], "timeout")
        self.assertEqual(
            [json.loads(row)["event_type"] for row in published],
            ["terminal", "late_backend_result"],
        )

    def test_new_booking_after_terminal_is_not_a_second_terminal(self):
        events = BenchmarkInstrumentation(metadata(), enabled=True)
        events.emit(
            "terminal",
            task_id="task-1",
            request_id="request-1",
            booking_id="booking-1",
            status="success",
        )
        late = events.emit(
            "terminal",
            task_id="task-1",
            request_id="request-1",
            booking_id="booking-2",
            status="success",
        )
        self.assertEqual(late["event_type"], "late_backend_result")
        self.assertEqual(late["backend_task_id"], "booking-2")

    def test_terminal_is_still_deduplicated_after_late_request_correlation(self):
        events = BenchmarkInstrumentation(metadata(), enabled=True)
        first = events.emit(
            "terminal",
            task_id="task-1",
            booking_id="booking-1",
            status="success",
        )
        events.correlate(request_id="request-1", booking_id="booking-1")

        duplicate = events.emit(
            "terminal",
            request_id="request-1",
            task_id="task-1",
            booking_id="booking-1",
            status="success",
        )

        self.assertEqual(first["event_type"], "terminal")
        self.assertIsNone(duplicate)

    def test_correlation_registry_is_local_to_each_instrumentation_instance(self):
        control_events = BenchmarkInstrumentation(metadata(), enabled=True)
        adapter_events = BenchmarkInstrumentation(metadata(), enabled=True)
        control_events.correlate(
            request_id="request-1",
            task_id="task-1",
            booking_id="booking-1",
        )

        action = adapter_events.emit(
            "action_start",
            booking_id="booking-1",
            activity_id="activity-1",
            goal_uuid="goal-1",
        )

        self.assertEqual(action["backend_task_id"], "booking-1")
        self.assertEqual(action["activity_id"], "activity-1")
        self.assertEqual(action["goal_uuid"], "goal-1")
        self.assertNotIn("request_id", action)
        self.assertNotIn("task_id", action)

    def test_publisher_errors_propagate_and_do_not_commit_terminal_dedup(self):
        attempts = []

        def publisher(encoded):
            attempts.append(json.loads(encoded))
            if len(attempts) == 1:
                raise RuntimeError("publisher unavailable")

        events = BenchmarkInstrumentation(
            metadata(), enabled=True, publisher=publisher
        )
        kwargs = dict(task_id="task-1", request_id="request-1", status="success")
        with self.assertRaisesRegex(RuntimeError, "publisher unavailable"):
            events.emit("terminal", **kwargs)
        terminal = events.emit("terminal", **kwargs)
        self.assertEqual(terminal["event_type"], "terminal")
        self.assertEqual([row["event_type"] for row in attempts], ["terminal", "terminal"])


class OptionalPublishingTests(unittest.TestCase):
    def test_disabled_instrumentation_has_no_clock_or_publisher_side_effects(self):
        def unexpected():
            raise AssertionError("disabled instrumentation read a clock")

        class Node:
            def create_publisher(self, *_args):
                raise AssertionError("disabled instrumentation created a ROS publisher")

        recorder = BenchmarkInstrumentation.from_ros(
            metadata(),
            Node(),
            clock=ClockTracker(monotonic=unexpected, wall=unexpected),
        )
        direct = BenchmarkInstrumentation(
            metadata(),
            publisher=lambda _encoded: self.fail("disabled publisher was called"),
            clock=ClockTracker(monotonic=unexpected, wall=unexpected),
        )
        self.assertFalse(recorder.enabled)
        self.assertFalse(direct.enabled)
        self.assertIsNone(recorder.emit("request"))
        self.assertIsNone(direct.emit("request"))
        self.assertIsNone(recorder.correlate())
        self.assertIsNone(recorder.correlation_for())

    def test_ros_string_publisher_is_lazy_and_serializes_json(self):
        messages = []

        class FakeString:
            def __init__(self, data=""):
                self.data = data

        class FakePublisher:
            def publish(self, message):
                messages.append(message)

        class Node:
            def create_publisher(self, message_type, topic, qos_depth):
                self.config = (message_type, topic, qos_depth)
                return FakePublisher()

        msg_module = types.ModuleType("std_msgs.msg")
        msg_module.String = FakeString
        std_module = types.ModuleType("std_msgs")
        std_module.msg = msg_module
        node = Node()
        with patch.dict(sys.modules, {"std_msgs": std_module, "std_msgs.msg": msg_module}):
            recorder = BenchmarkInstrumentation.from_ros(
                metadata(),
                node,
                enabled=True,
                topic="/test/events",
                qos_depth=5,
            )
            event = recorder.emit("request", task_id="task-1", request_id="req-1")

        self.assertEqual(node.config, (FakeString, "/test/events", 5))
        self.assertEqual(json.loads(messages[0].data), event)

    def test_action_terminal_task_terminal_and_stop_confirmation_are_distinct(self):
        events = BenchmarkInstrumentation(metadata(), enabled=True)
        identifiers = dict(
            task_id="task-1",
            booking_id="booking-1",
            goal_uuid="goal-1",
            robot_id="robot1",
        )

        action_terminal = events.emit(
            "action_terminal", **identifiers, status=5
        )
        task_terminal = events.emit(
            "terminal", **identifiers, status="canceled"
        )
        stop_confirmed = events.emit("stop_confirmed", **identifiers)

        self.assertEqual(action_terminal["event_type"], "action_terminal")
        self.assertEqual(action_terminal["status"], 5)
        self.assertEqual(task_terminal["event_type"], "terminal")
        self.assertEqual(stop_confirmed["event_type"], "stop_confirmed")
        self.assertEqual(
            [
                action_terminal["event_type"],
                task_terminal["event_type"],
                stop_confirmed["event_type"],
            ],
            ["action_terminal", "terminal", "stop_confirmed"],
        )


class ExistingOutputCompatibilityTests(unittest.TestCase):
    def test_events_normalize_and_keep_metrics_dashboard_output_shape(self):
        runs = []
        for backend in ("fsm", "rmf"):
            recorder = BenchmarkInstrumentation(metadata(backend), enabled=True)
            task_id = f"task-{backend}"
            booking_id = f"booking-{backend}"
            goal_uuid = f"goal-{backend}"
            rows = [
                recorder.emit("run_start"),
                recorder.emit(
                    "request",
                    request_id=f"request-{backend}",
                    task_id=task_id,
                    robot_id="robot1",
                ),
                recorder.emit(
                    "assigned",
                    request_id=f"request-{backend}",
                    task_id=task_id,
                    booking_id=booking_id,
                    robot_id="robot1",
                ),
                recorder.emit(
                    "start",
                    task_id=task_id,
                    booking_id=booking_id,
                    robot_id="robot1",
                ),
                recorder.emit(
                    "action_start",
                    task_id=task_id,
                    booking_id=booking_id,
                    goal_uuid=goal_uuid,
                    robot_id="robot1",
                ),
                recorder.emit(
                    "action_terminal",
                    task_id=task_id,
                    booking_id=booking_id,
                    goal_uuid=goal_uuid,
                    status="succeeded",
                    robot_id="robot1",
                ),
                recorder.emit(
                    "terminal",
                    task_id=task_id,
                    booking_id=booking_id,
                    goal_uuid=goal_uuid,
                    status="success",
                    robot_id="robot1",
                ),
                recorder.emit("coverage", covers=["collision"]),
            ]
            normalized = normalize(rows)
            runs.extend(summarize(events) for events in normalized.values())

        with tempfile.TemporaryDirectory() as temporary:
            output = Path(temporary) / "report"
            generate(runs, "measured", output)
            metrics = json.loads((output / "metrics.json").read_text())
            self.assertEqual(set(metrics), {"mode", "excluded", "runs", "comparisons"})
            self.assertTrue(metrics["runs"])
            self.assertTrue(metrics["comparisons"])
            for run in metrics["runs"]:
                self.assertTrue({"metadata", "metrics", "robots"} <= set(run))
                self.assertIsInstance(run["metadata"], dict)
                self.assertIsInstance(run["metrics"], dict)
            with (output / "comparison.csv").open(newline="") as stream:
                headers = set(next(__import__("csv").reader(stream)))
            self.assertTrue({"group", "metric", "delta", "percent", "verdict"} <= headers)


if __name__ == "__main__":
    unittest.main()
