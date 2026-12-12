"""Lightweight, optional event instrumentation for RMF benchmark runs."""

import json
import math
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Callable, Mapping

METADATA_FIELDS = (
    "run_id",
    "scenario_id",
    "backend",
    "environment",
    "evidence_type",
    "source_sha",
    "config_id",
    "robot_count",
)
IDENTITY_FIELDS = ("request_id", "task_id", "booking_id", "activity_id", "goal_uuid")
TASK_EVENT_TYPES = {
    "request",
    "assigned",
    "start",
    "terminal",
    "cancel_requested",
    "stop_confirmed",
    "duplicate_execution",
    "state_confusion",
}
TERMINAL_STATUSES = {"success", "failure", "canceled", "timeout"}
_RESERVED_FIELDS = {
    "schema_version",
    *METADATA_FIELDS,
    "event_id",
    "event_type",
    "timestamp",
    "clock_type",
    "clock_epoch",
    "monotonic_time_s",
    "wall_time_s",
    "ros_time_s",
}


def _finite_seconds(value, name):
    if isinstance(value, bool):
        raise ValueError(f"{name} must be a finite number")
    try:
        result = float(value)
    except (TypeError, ValueError) as error:
        raise ValueError(f"{name} must be a finite number") from error
    if not math.isfinite(result):
        raise ValueError(f"{name} must be a finite number")
    return result


def _identity_value(name, value):
    if value is None:
        return None
    if name == "goal_uuid" and isinstance(value, bytes):
        value = value.hex()
    if not isinstance(value, str) or not value:
        raise ValueError(f"{name} must be a non-empty string")
    return value


def _validated_metadata(metadata):
    values = dict(metadata)
    values.setdefault("schema_version", 1)
    missing = [key for key in METADATA_FIELDS if values.get(key) in (None, "")]
    if missing:
        raise ValueError(f"missing event metadata: {', '.join(missing)}")
    if values["schema_version"] != 1:
        raise ValueError("schema_version must be 1")
    if values["backend"] not in {"fsm", "rmf"}:
        raise ValueError("backend must be fsm or rmf")
    if values["evidence_type"] not in {
        "fixture",
        "mock",
        "fake_e2e",
        "isaac",
        "historical",
    }:
        raise ValueError("unknown evidence_type")
    expected_environment = {"fake_e2e": "fake", "isaac": "isaac"}.get(
        values["evidence_type"]
    )
    if expected_environment and values["environment"] != expected_environment:
        raise ValueError("environment conflicts with evidence_type")
    count = values["robot_count"]
    if isinstance(count, bool) or not isinstance(count, int) or count < 1:
        raise ValueError("robot_count must be a positive integer")
    if "measurement_stage" in values and values["measurement_stage"] not in {
        "preliminary",
        "final",
    }:
        raise ValueError("measurement_stage must be preliminary or final")
    if (
        values.get("measurement_stage") == "final"
        and values["evidence_type"] not in {"fake_e2e", "isaac"}
    ):
        raise ValueError("final measurement requires fake_e2e or isaac evidence")
    return values


@dataclass(frozen=True)
class ClockSnapshot:
    timestamp: float
    clock_type: str
    clock_epoch: int
    monotonic_time_s: float
    wall_time_s: float
    ros_time_s: float | None = None


class ClockTracker:
    """Capture monotonic/wall time and detect backwards ROS clock resets."""

    def __init__(
        self,
        *,
        monotonic: Callable[[], float] = time.monotonic,
        wall: Callable[[], float] = time.time,
    ):
        self._monotonic = monotonic
        self._wall = wall
        self._previous_ros_time = None
        self._ros_epoch = 0
        self._lock = threading.Lock()

    def snapshot(self, ros_time_s=None):
        with self._lock:
            monotonic_time = _finite_seconds(self._monotonic(), "monotonic_time_s")
            wall_time = _finite_seconds(self._wall(), "wall_time_s")
            if ros_time_s is None:
                return ClockSnapshot(
                    timestamp=monotonic_time,
                    clock_type="monotonic",
                    clock_epoch=0,
                    monotonic_time_s=monotonic_time,
                    wall_time_s=wall_time,
                )

            ros_time = _finite_seconds(ros_time_s, "ros_time_s")
            if (
                self._previous_ros_time is not None
                and ros_time < self._previous_ros_time
            ):
                self._ros_epoch += 1
            self._previous_ros_time = ros_time
            return ClockSnapshot(
                timestamp=ros_time,
                clock_type="ros_sim",
                clock_epoch=self._ros_epoch,
                monotonic_time_s=monotonic_time,
                wall_time_s=wall_time,
                ros_time_s=ros_time,
            )


def create_event(
    metadata: Mapping,
    event_type: str,
    *,
    clock: ClockSnapshot,
    event_id=None,
    **fields,
):
    """Create one schema-v1 event without publishing or retaining it."""
    base = _validated_metadata(metadata)
    if not isinstance(event_type, str) or not event_type:
        raise ValueError("event_type must be a non-empty string")
    if event_type in TASK_EVENT_TYPES and not fields.get("task_id"):
        raise ValueError(f"{event_type} requires task_id")
    if (
        event_type == "terminal"
        and fields.get("status") not in TERMINAL_STATUSES
    ):
        raise ValueError(
            f"terminal status must be one of {', '.join(sorted(TERMINAL_STATUSES))}"
        )
    if clock.clock_type not in {"monotonic", "wall", "ros_sim"}:
        raise ValueError("unknown clock_type")
    if (
        isinstance(clock.clock_epoch, bool)
        or not isinstance(clock.clock_epoch, int)
        or clock.clock_epoch < 0
    ):
        raise ValueError("clock_epoch must be a non-negative integer")
    if clock.clock_type == "ros_sim" and clock.ros_time_s is None:
        raise ValueError("ros_sim clock requires ros_time_s")
    reserved = _RESERVED_FIELDS.intersection(fields)
    if reserved:
        raise ValueError(f"event fields override reserved keys: {', '.join(sorted(reserved))}")

    identifier = uuid.uuid4().hex if event_id is None else event_id
    if not isinstance(identifier, str) or not identifier:
        raise ValueError("event_id must be a non-empty string")
    event = {
        **base,
        **fields,
        "event_id": identifier,
        "event_type": event_type,
        "timestamp": _finite_seconds(clock.timestamp, "timestamp"),
        "clock_type": clock.clock_type,
        "clock_epoch": clock.clock_epoch,
        "monotonic_time_s": _finite_seconds(
            clock.monotonic_time_s, "monotonic_time_s"
        ),
        "wall_time_s": _finite_seconds(clock.wall_time_s, "wall_time_s"),
    }
    if clock.ros_time_s is not None:
        event["ros_time_s"] = _finite_seconds(clock.ros_time_s, "ros_time_s")
    return event


def create_ros_string_publisher(node, topic="/benchmark/events", qos_depth=10):
    """Create a lazy ROS String JSON publisher; importing ROS is opt-in."""
    from std_msgs.msg import String

    publisher = node.create_publisher(String, topic, qos_depth)

    def publish(encoded_event):
        publisher.publish(String(data=encoded_event))

    return publish


@dataclass
class _RequestState:
    identities: dict = field(default_factory=dict)
    terminal_status: str | None = None
    terminal_event_id: str | None = None
    terminal_booking_ids: set = field(default_factory=set)
    terminal_order: int | None = None


class BenchmarkInstrumentation:
    """Build and optionally publish correlated benchmark events."""

    def __init__(
        self,
        metadata: Mapping,
        *,
        enabled=False,
        publisher: Callable[[str], None] | None = None,
        clock: ClockTracker | None = None,
    ):
        self.enabled = bool(enabled)
        self.metadata = (
            _validated_metadata(metadata) if self.enabled else dict(metadata)
        )
        self.publisher = publisher
        self.clock = clock if clock is not None else ClockTracker()
        self._states = {}
        self._aliases = {}
        self._next_state = 0
        self._event_order = 0
        self._lock = threading.RLock()

    @classmethod
    def from_ros(
        cls,
        metadata,
        node,
        *,
        enabled=False,
        topic="/benchmark/events",
        qos_depth=10,
        clock=None,
    ):
        if not enabled:
            return cls(metadata, enabled=False, clock=clock)
        metadata = _validated_metadata(metadata)
        return cls(
            metadata,
            enabled=True,
            publisher=create_ros_string_publisher(node, topic, qos_depth),
            clock=clock,
        )

    def correlate(
        self,
        *,
        request_id=None,
        task_id=None,
        booking_id=None,
        activity_id=None,
        goal_uuid=None,
    ):
        """Join known IDs; useful when a booking or Action ID arrives late."""
        if not self.enabled:
            return None
        with self._lock:
            identities = self._normalize_identities(
                request_id, task_id, booking_id, activity_id, goal_uuid
            )
            if not identities:
                raise ValueError("at least one correlation ID is required")
            state = self._bind(identities)
            return self._unambiguous_identities(state)

    def correlation_for(
        self,
        *,
        request_id=None,
        task_id=None,
        booking_id=None,
        activity_id=None,
        goal_uuid=None,
    ):
        """Return unambiguous known IDs without changing the correlation map."""
        if not self.enabled:
            return None
        with self._lock:
            identities = self._normalize_identities(
                request_id, task_id, booking_id, activity_id, goal_uuid
            )
            state_ids = {
                self._aliases[identity]
                for identity in identities.items()
                if identity in self._aliases
            }
            if len(state_ids) != 1:
                return None
            canonical = next(iter(state_ids))
            return self._unambiguous_identities(self._states[canonical])

    def emit(
        self,
        event_type,
        *,
        request_id=None,
        task_id=None,
        booking_id=None,
        activity_id=None,
        goal_uuid=None,
        ros_time_s=None,
        status=None,
        event_id=None,
        **fields,
    ):
        """Create and optionally publish an event; disabled calls are true no-ops."""
        if not self.enabled:
            return None
        with self._lock:
            identities = self._normalize_identities(
                request_id, task_id, booking_id, activity_id, goal_uuid
            )
            state = self._bind(identities) if identities else None
            known = self._unambiguous_identities(state) if state else {}
            event_fields = dict(fields)
            for name in IDENTITY_FIELDS:
                if name == "booking_id":
                    continue
                if name in identities:
                    event_fields[name] = identities[name]
                elif name in known:
                    event_fields[name] = known[name]
            if booking_id is not None:
                event_fields["backend_task_id"] = identities["booking_id"]
            elif state and len(state.identities.get("booking_id", ())) == 1:
                event_fields["backend_task_id"] = known["booking_id"]
            if status is not None:
                event_fields["status"] = status

            if event_type in TASK_EVENT_TYPES and not event_fields.get("task_id"):
                raise ValueError(f"{event_type} requires task_id")
            if event_type == "terminal" and status not in TERMINAL_STATUSES:
                raise ValueError(
                    f"terminal status must be one of {', '.join(sorted(TERMINAL_STATUSES))}"
                )

            emitted_type = event_type
            if event_type == "terminal" and state and state.terminal_status is not None:
                same_booking = (
                    booking_id is None
                    or booking_id in state.terminal_booking_ids
                )
                if status == state.terminal_status and same_booking:
                    return None
                emitted_type = "late_backend_result"
                event_fields["previous_terminal_status"] = state.terminal_status
                event_fields["previous_terminal_event_id"] = state.terminal_event_id

            snapshot = self.clock.snapshot(ros_time_s)
            event = create_event(
                self.metadata,
                emitted_type,
                clock=snapshot,
                event_id=event_id,
                **event_fields,
            )
            if self.publisher is not None:
                self.publisher(
                    json.dumps(
                        event,
                        ensure_ascii=False,
                        allow_nan=False,
                        separators=(",", ":"),
                    )
                )

            if event_type == "terminal" and emitted_type == "terminal" and state:
                self._event_order += 1
                state.terminal_status = status
                state.terminal_event_id = event["event_id"]
                state.terminal_order = self._event_order
                if booking_id is not None:
                    state.terminal_booking_ids.add(booking_id)
            return event

    def _normalize_identities(
        self, request_id, task_id, booking_id, activity_id, goal_uuid
    ):
        values = {
            "request_id": request_id,
            "task_id": task_id,
            "booking_id": booking_id,
            "activity_id": activity_id,
            "goal_uuid": goal_uuid,
        }
        return {
            name: normalized
            for name, value in values.items()
            if (normalized := _identity_value(name, value)) is not None
        }

    def _bind(self, identities):
        known = {
            self._aliases[(name, value)]
            for name, value in identities.items()
            if (name, value) in self._aliases
        }
        if known:
            canonical = min(known)
        else:
            canonical = self._next_state
            self._next_state += 1
            self._states[canonical] = _RequestState()

        state = self._states[canonical]
        for other in sorted(known - {canonical}):
            merged = self._states.pop(other)
            for name, values in merged.identities.items():
                state.identities.setdefault(name, set()).update(values)
            if (
                merged.terminal_order is not None
                and (
                    state.terminal_order is None
                    or merged.terminal_order < state.terminal_order
                )
            ):
                state.terminal_status = merged.terminal_status
                state.terminal_event_id = merged.terminal_event_id
                state.terminal_booking_ids = set(merged.terminal_booking_ids)
                state.terminal_order = merged.terminal_order
        for name, values in state.identities.items():
            for value in values:
                self._aliases[(name, value)] = canonical
        for name, value in identities.items():
            state.identities.setdefault(name, set()).add(value)
            self._aliases[(name, value)] = canonical
        return state

    @staticmethod
    def _unambiguous_identities(state):
        return {
            name: next(iter(values))
            for name, values in state.identities.items()
            if len(values) == 1
        }
