# Benchmark event instrumentation

This directory contains an optional, standard-library event producer for the
schema-v1 contract in `tools/l3/benchmark/DATA_SCHEMA.md`. It does not change
the benchmark collector, reducer, dashboard, or robot-control paths.

The public reference tree has no `INTEGRATION_PLAN.md`; this implementation
uses the C1 scope in the task request and the checked-in event schema. The
module is inert unless enabled and can publish compact JSON through an
optional `std_msgs/msg/String` publisher.

## Event and clock contract

`create_event()` creates one structured event. `BenchmarkInstrumentation.emit()`
adds run metadata, a unique `event_id`, and known correlation IDs. `task_id`
is the benchmark's logical request ID; `request_id` is the API request ID;
`booking_id` is written as schema field `backend_task_id`; `activity_id` and
`goal_uuid` are kept separately.

Each event has a primary `timestamp`, `clock_type`, and `clock_epoch`.
Monotonic time is the default primary clock. Supplying `ros_time_s` makes ROS
simulation time primary and also records `monotonic_time_s`, `wall_time_s`,
and `ros_time_s`. `wall_time_s` is Unix wall time for human correlation; it
must not be used for duration calculations. Equal or paused ROS time does not
change the epoch. A strictly decreasing ROS time increments the epoch.

```python
from tools.benchmark_instrumentation import BenchmarkInstrumentation

events = BenchmarkInstrumentation({
    "run_id": "fake-s01-fsm-001",
    "scenario_id": "S01",
    "backend": "fsm",
    "environment": "fake",
    "evidence_type": "fake_e2e",
    "source_sha": "source-sha",
    "config_id": "s01",
    "robot_count": 1,
})

events.emit("request", task_id="repair-task-1", request_id="api-request-1")
events.correlate(
    request_id="api-request-1",
    task_id="repair-task-1",
    booking_id="rmf-booking-1",
)
events.emit(
    "action_start",
    task_id="repair-task-1",
    booking_id="rmf-booking-1",
    activity_id="activity-1",
    goal_uuid="goal-uuid",
)
```

An event can arrive before its related IDs. Call `correlate()` when the
relationship becomes known; subsequent events inherit only unambiguous IDs.
Conflicting terminal updates do not create a second `terminal` event. An
identical terminal is suppressed; a different late result is emitted as
`late_backend_result` with the original terminal status and event ID.

## Optional ROS publishing

```python
events = BenchmarkInstrumentation.from_ros(
    metadata,
    node,
    enabled=instrumentation_enabled,
    topic="/benchmark/events",
)
```

ROS imports and publisher creation are lazy. When `enabled=False`, `emit()`,
`correlate()`, and `correlation_for()` return without reading clocks,
serializing, or publishing. Publisher and serialization failures propagate to
the caller.

## Tests

From this directory:

```bash
python3 -B -m unittest discover -s tests -v
```

The tests cover ROS clock pauses and resets, delayed ID correlation, missing
request context, duplicate/late terminal events, disabled side effects,
mocked String publication, and compatibility with the existing benchmark
normalizer and report output shape.
