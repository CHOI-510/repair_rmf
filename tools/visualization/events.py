"""Normalize evidence without inferring motion or safety from task state."""
import json
import math
from collections import deque
from itertools import groupby
from threading import Lock

TASK_STATES = {
    "uninitialized", "queued", "pending", "dispatched", "underway", "active", "completed",
    "failed", "canceled", "cancelled", "killed", "blocked", "delayed",
    "standby", "skipped", "error",
}
TYPES = {"pose", "robot", "plan", "schedule", "task", "notice", "traffic", "zone", "lanes", "level", "equipment"}


def task_update(state, request_id=None, task_id=None):
    booking = state.get("booking") or {}
    assigned = state.get("assigned_to") or {}
    phases = state.get("phases") or {}
    phase = phases.get(str(state.get("active")), {}) if isinstance(phases, dict) else {}
    phase_events = phase.get("events") or {}
    activities = [phase.get("detail") or state.get("detail")]
    if isinstance(phase_events, dict):
        activities.extend(
            {"name": event.get("name"), "status": event.get("status")}
            for event in phase_events.values()
        )
    phase_label = phase.get("category") or phase.get("label")
    status = state.get("status")
    return {
        "type": "task", "key": task_id or booking.get("id") or request_id,
        "status": status if isinstance(status, str) and status in TASK_STATES else "UNKNOWN",
        "robot": assigned.get("name"), "request_id": request_id,
        "rmf_id": task_id or booking.get("id"), "category": state.get("category"),
        "phase": phase_label, "activity": phase.get("final_event_id"),
        "details": [item for item in activities if item],
    }


def load_recording(path):
    """Read normalized JSONL or the Level 3 task-client JSON report."""
    if path.suffix == ".json":
        report = json.loads(path.read_text())
        events = []
        for index, item in enumerate(report["events"]):
            state = item.get("rmf_state")
            if isinstance(state, dict):
                event = task_update(state, item.get("request_id") or report.get("request_id"),
                                    item.get("task_id") or report.get("task_id"))
            else:
                event = {"type": "notice", "key": item.get("request_id") or "task-client",
                         "status": item.get("event_type") or "UNKNOWN", "detail": item.get("failure_reason"),
                         "source": "Level 3 task-client lifecycle"}
            events.append(dict(event, at=item["timestamp"], id=f"l3:{index}"))
    else:
        events = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
    for event in events:
        if (event["type"] not in TYPES or not isinstance(event["key"], str)
                or not isinstance(event["id"], str) or not math.isfinite(event["at"])):
            raise ValueError(f"invalid event in {path}")
    return sorted(events, key=lambda event: event["at"])


class Monitor:
    def __init__(self, mode, events=(), speed=1.0):
        self.mode = mode
        self.speed = speed
        self.lock = Lock()
        self.started = None
        self.events = iter(events)
        self.next_event = next(self.events, None)
        self.zero = self.next_event["at"] if self.next_event else 0
        self.records = {kind: {} for kind in TYPES}
        self.log = deque(maxlen=60)
        self.seen = {}
        self.trails = {}

    def apply(self, event):
        with self.lock:
            self._apply(event)

    def _apply(self, event):
        event_id = event["id"]
        records = self.records[event["type"]]
        old = records.get(event["key"])
        if event_id in self.seen or (old and event["at"] < old["at"]):
            return
        self.seen[event_id] = None
        if len(self.seen) > 4096:
            del self.seen[next(iter(self.seen))]
        if event["type"] == "task" and old:
            event = {**old, **{k: v for k, v in event.items() if v is not None}}
        records[event["key"]] = event
        if event["type"] == "pose":
            trail = self.trails.setdefault(event["key"], deque(maxlen=240))
            point = [event["x"], event["y"], event["level"]]
            if old and event["at"] - old["at"] > 3:
                trail.clear()
            if not trail or trail[-1] != point:
                trail.append(point)
        elif event["type"] not in {"robot", "plan", "schedule"}:
            self.log.append(event)

    def snapshot(self, now):
        with self.lock:
            if self.started is None:
                self.started = now
            live = self.mode.startswith("live")
            elapsed = (now - self.started) * self.speed
            cursor = now if live else self.zero + elapsed
            while self.next_event and self.next_event["at"] <= cursor:
                self._apply(self.next_event)
                self.next_event = next(self.events, None)
            robots = []
            ids = {"robot1", "robot2"} | self.records["pose"].keys() | self.records["robot"].keys()
            for name in sorted(ids):
                pose = self.records["pose"].get(name)
                state = self.records["robot"].get(name)
                plan = self.records["plan"].get(name)
                schedule = self.records["schedule"].get(name)
                age = cursor - pose["at"] if pose else None
                availability = ("OFFLINE" if age is None or age > 10
                                else "STALE" if age > 3 else "FRESH")
                if state and state.get("status") == "OFFLINE" and cursor - state["at"] <= 3:
                    availability = "OFFLINE"
                trail = [list(points) for _, points in groupby(
                    self.trails.get(name, ()), key=lambda point: point[2]
                )]
                robots.append({
                    "name": name, "pose": pose, "age": age, "availability": availability,
                    "state": state.get("status", "UNKNOWN") if state and cursor - state["at"] <= 3
                    else "UNKNOWN",
                    "plan": plan if plan and (not live or cursor - plan["at"] <= 3) else None,
                    "schedule": schedule if schedule and (not live or cursor - schedule["at"] <= 3) else None,
                    "trail": trail,
                })
            return {
                "robots": robots, "events": list(reversed(self.log)), "cursor": cursor,
                "elapsed": elapsed if not live else None, "replay_complete": not live and not self.next_event,
                **{key: list(self.records[key].values()) for key in
                   ("task", "traffic", "zone", "lanes", "level", "equipment")},
            }
