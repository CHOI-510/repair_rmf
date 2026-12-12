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
TERMINAL = {"completed", "failed", "canceled", "cancelled", "killed", "success", "skipped"}
TYPES = {"health", "pose_health", "control", "registration", "participant", "pose", "robot", "plan", "schedule", "task", "notice", "traffic", "zone", "lanes", "level", "equipment"}


def task_update(state, request_id=None, task_id=None):
    if not isinstance(state, dict):
        raise ValueError("expected RMF task object")
    if state.get("type") == "task_state_update":
        state = state.get("data")
        if not isinstance(state, dict):
            raise ValueError("expected task_state_update.data")
    booking = state.get("booking")
    booking = booking if isinstance(booking, dict) else {}
    assigned = state.get("assigned_to")
    assigned = assigned if isinstance(assigned, dict) else {}
    phases = state.get("phases")
    active = state.get("active")
    completed = state.get("completed") or []
    if active is None and isinstance(completed, list) and completed:
        active = completed[-1]
    phase = phases.get(str(active), {}) if isinstance(phases, dict) else {}
    phase = phase if isinstance(phase, dict) else {}
    phase_events = phase.get("events") or {}
    activities = [phase.get("detail") or state.get("detail")]
    if isinstance(phase_events, dict):
        activities.extend(
            {"name": event.get("name"), "status": event.get("status")}
            for event in phase_events.values() if isinstance(event, dict)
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
        if "robots" in report and "scenario_id" in report and report.get("data_kind") in {"actual", "fixture"}:
            return l2_summary(report, path)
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
        from input_formats import evidence_event
        rows = [json.loads(line) for line in path.read_text().splitlines() if line.strip()]
        clocks = {(row.get("clock_type"), row.get("clock_epoch", 0)) for row in rows
                  if row.get("timestamp") is not None and "clock_type" in row}
        if len(clocks) > 1:
            raise ValueError("Replay requires one clock and epoch per file")
        events = [evidence_event(row) for row in rows if "type" in row or row.get("timestamp") is not None]
    for event in events:
        if (event["type"] not in TYPES or not isinstance(event["key"], str)
                or not isinstance(event["id"], str) or not math.isfinite(event["at"])):
            raise ValueError(f"invalid event in {path}")
    return sorted(events, key=lambda event: event["at"])


def l2_summary(report, path):
    """Display only recorded terminal/negotiation evidence in a post-run snapshot."""
    at = float(report.get("requested_unix_s") or 0)
    source = f"Level 2 result · {report['data_kind']}"
    events = []
    for index, row in enumerate(report["robots"]):
        robot = row["robot"]
        booking = row.get("task_id")
        terminal = row.get("terminal")
        events.append({"type": "task", "key": booking or robot, "rmf_id": booking,
                       "status": terminal if terminal in TASK_STATES else "UNKNOWN",
                       "robot": robot, "id": f"l2:task:{index}", "at": at, "source": source,
                       "details": ["최종 결과 스냅샷 · 이벤트별 시각 없음"]})
    if path.with_name("observations.json").is_file():
        observations = json.loads(path.with_name("observations.json").read_text())
        for index, item in enumerate(observations.get("negotiation", [])):
            kind = item.get("type")
            if kind == "NegotiationNotice":
                status = "NEGOTIATION"
            elif kind == "NegotiationConclusion":
                status = {True: "RESOLVED", False: "ABANDONED"}.get(item.get("resolved"), "UNKNOWN")
            else:
                status = "UNKNOWN"
            events.append({"type": "traffic", "key": str(item.get("conflict_version", index)),
                           "id": f"l2:notice:{index}", "status": status, "source": source, "at": at})
    return events


class Monitor:
    def __init__(self, mode, events=(), speed=1.0, robots=("robot1", "robot2")):
        self.mode = mode
        self.robots = set(robots)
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
        late_source = (old and old.get("source_order") is not None
                       and event.get("source_order") is not None
                       and old.get("source_stream") == event.get("source_stream")
                       and event["source_order"] < old["source_order"])
        if event_id in self.seen or (old and event["at"] < old["at"]) or late_source:
            return
        if (event["type"] == "task" and old and old.get("status") in TERMINAL
                and event.get("status") != old["status"] and not event.get("confirmed_reopen")):
            return
        self.seen[event_id] = None
        if len(self.seen) > 4096:
            del self.seen[next(iter(self.seen))]
        if event["type"] == "task" and old:
            event = {**old, **{k: v for k, v in event.items() if v is not None}}
        records[event["key"]] = event
        if event["type"] == "pose_health" and event.get("status") == "CLOCK_RESET":
            self.trails.pop(event["key"], None)
        if event["type"] == "pose":
            trail = self.trails.setdefault(event["key"], deque(maxlen=240))
            point = [event["x"], event["y"], event["level"]]
            if old and event["at"] - old["at"] > 3:
                trail.clear()
            if not trail or trail[-1] != point:
                trail.append(point)
        elif event["type"] not in {"robot", "plan", "schedule", "health", "control", "registration", "participant"}:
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
            ids = self.robots | self.records["pose"].keys() | self.records["robot"].keys()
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
                quality = self.records["pose_health"].get(name)
                if quality and (not pose or quality["at"] >= pose["at"]):
                    availability = "STALE" if availability == "FRESH" else availability
                registration = self.records["registration"].get(name)
                trail = [list(points) for _, points in groupby(
                    self.trails.get(name, ()), key=lambda point: point[2]
                )]
                reported = state.get("status", "UNKNOWN") if state and cursor - state["at"] <= 3 else "UNKNOWN"
                if availability == "OFFLINE" or (availability == "STALE" and reported in {"IDLE", "CHARGING"}):
                    reported = "UNKNOWN"
                robots.append({
                    "name": name, "pose": pose, "age": age, "availability": availability,
                    "state": reported,
                    "plan": plan if plan and (not live or cursor - plan["at"] <= 3) else None,
                    "schedule": schedule if schedule and (not live or cursor - schedule["at"] <= 3) else None,
                    "trail": trail, "pose_health": quality if quality and (
                        not pose or quality["at"] >= pose["at"]) else None,
                    "participant": self.records["participant"].get(name),
                    "registration": registration if registration and cursor - registration["at"] <= 3
                    else None,
                })
            return {
                "robots": robots, "events": list(reversed(self.log)), "cursor": cursor,
                "elapsed": elapsed if not live else None, "replay_complete": not live and not self.next_event,
                "sources": [{**item, "age": cursor - item["at"]}
                            for item in self.records["health"].values()],
                "control": self.records["control"].get("control"),
                **{key: list(self.records[key].values()) for key in
                   ("task", "traffic", "zone", "lanes", "level", "equipment")},
            }
