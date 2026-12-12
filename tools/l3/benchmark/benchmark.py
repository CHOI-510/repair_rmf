"""Normalize benchmark events and calculate run metrics (stdlib only)."""
import argparse
import csv
import json
import math
from collections import Counter, defaultdict
from pathlib import Path
from statistics import mean, median, pstdev, stdev

KEYS = ("run_id", "scenario_id", "backend", "environment", "evidence_type",
        "source_sha", "config_id", "robot_count")
EVIDENCE = {"fixture", "mock", "fake_e2e", "isaac", "historical"}
TERMINAL = {"success", "failure", "canceled", "timeout"}
TASK_EVENTS = {"request", "assigned", "start", "terminal", "cancel_requested",
               "stop_confirmed", "duplicate_execution", "state_confusion"}
COUNTS = {"negotiation": "negotiations", "yield": "yields", "wait_start": "waits",
          "lane_closure": "lane_closures", "collision": "collisions", "risk": "risks",
          "duplicate_execution": "duplicate_executions", "state_confusion": "state_confusions",
          "zone_lock": "zone_locks", "zone_unlock": "zone_unlocks"}


def read(path, mapping=None):
    path = Path(path)
    with path.open() as stream:
        if path.suffix == ".csv":
            rows = list(csv.DictReader(stream))
        elif path.suffix == ".jsonl":
            rows = [json.loads(line) for line in stream if line.strip()]
        else:
            rows = json.load(stream)
            if isinstance(rows, dict):
                rows = rows["events"]
    if not isinstance(rows, list):
        raise ValueError("expected an event array")
    mapping = mapping or {}
    records = []
    for row in rows:
        event = dict(mapping.get("defaults", {}))
        event.update({mapping.get("fields", {}).get(key, key): value
                      for key, value in row.items() if value not in (None, "")})
        for key, aliases in mapping.get("values", {}).items():
            if key in event:
                event[key] = aliases.get(str(event[key]), event[key])
        records.append(event)
    return records


def normalize(rows):
    runs = defaultdict(dict)
    metadata = {}
    for row in rows:
        event = dict(row)
        stage = event.setdefault("measurement_stage", "preliminary")
        if stage not in {"preliminary", "final"} or (stage == "final" and event.get("evidence_type") not in {"fake_e2e", "isaac"}):
            raise ValueError("invalid measurement_stage")
        for key in (*KEYS, "schema_version", "event_type", "clock_type"):
            if event.get(key) in (None, ""):
                raise ValueError(f"missing {key}")
        for key in ("robot_count", "schema_version", "clock_epoch"):
            value = float(event.get(key, 0))
            if not value.is_integer():
                raise ValueError(f"invalid integer: {key}")
            event[key] = int(value)
        untimed = event["evidence_type"] == "historical" and event["event_type"] == "verification"
        if event.get("timestamp") is None and not untimed:
            raise ValueError("missing timestamp")
        event["timestamp"] = float(event["timestamp"]) if event.get("timestamp") is not None else None
        if (event["schema_version"] != 1 or event["robot_count"] < 1
                or event["clock_epoch"] < 0 or (event["timestamp"] is not None and not math.isfinite(event["timestamp"]))):
            raise ValueError("invalid version, robot count, epoch or timestamp")
        if event["backend"] not in {"fsm", "rmf"} or event["evidence_type"] not in EVIDENCE:
            raise ValueError("unknown backend or evidence type")
        expected = {"fake_e2e": "fake", "isaac": "isaac"}.get(event["evidence_type"])
        if expected and event["environment"] != expected:
            raise ValueError("environment conflicts with evidence")
        if event["clock_type"] not in {"monotonic", "wall", "ros_sim"} and not (
            untimed and event["clock_type"] == "unknown" and event["timestamp"] is None
        ):
            raise ValueError("unknown clock type")
        kind = event["event_type"]
        if kind in TASK_EVENTS and not event.get("task_id"):
            raise ValueError(f"{kind} requires task_id")
        if kind == "terminal" and event.get("status") not in TERMINAL:
            raise ValueError("invalid terminal status")
        if kind == "coverage":
            if isinstance(event.get("covers"), str):
                event["covers"] = event["covers"].split(",")
            if not isinstance(event.get("covers"), list) or any(k not in COUNTS for k in event["covers"]):
                raise ValueError("invalid coverage declaration")
        for key in ("path_distance", "minimum_robot_distance", "wait_duration", "active_duration"):
            if key in event:
                event[key] = float(event[key])
                if event[key] < 0 or not math.isfinite(event[key]):
                    raise ValueError(f"invalid {key}")
        meta = tuple(event[key] for key in (*KEYS, "measurement_stage"))
        run = event["run_id"]
        if metadata.setdefault(run, meta) != meta:
            raise ValueError(f"conflicting run metadata: {run}")
        payload = json.dumps(event, sort_keys=True, allow_nan=False)
        identity = ("id", event["event_id"]) if event.get("event_id") else ("payload", payload)
        if runs[run].setdefault(identity, payload) != payload:
            raise ValueError(f"conflicting event identity: {run}")
    return {key: [json.loads(item) for item in values.values()] for key, values in runs.items()}


def stats(values):
    return dict(n=len(values), mean=mean(values) if values else None,
                median=median(values) if values else None,
                min=min(values, default=None), max=max(values, default=None),
                stddev=stdev(values) if len(values) > 1 else None)


def clock(event):
    return event["clock_type"], event["clock_epoch"]


def seconds(first, last):
    if first and last and clock(first) == clock(last) and first["timestamp"] <= last["timestamp"]:
        return last["timestamp"] - first["timestamp"]
    return None


def only(items):
    return items[0] if len(items) == 1 else None


def sampled_distance(points, request, terminal):
    """Estimate covered path on one frame/timebase with bounded sample gaps."""
    if len(points) < 2 or not request or not terminal:
        return None
    if len({clock(e) for e in [request, terminal, *points]}) != 1:
        return None
    frames = {e.get("frame_id") for e in points}
    if len(frames) != 1 or not next(iter(frames)):
        return None
    try:
        samples = sorted((float(e.get("observed_at", e["timestamp"])), float(e["x"]), float(e["y"]))
                         for e in points)
    except (ValueError, TypeError, KeyError):
        return None
    if not all(math.isfinite(n) for point in samples for n in point):
        return None
    intervals = [b[0] - a[0] for a, b in zip(samples, samples[1:])]
    edges = [samples[0][0] - request["timestamp"], terminal["timestamp"] - samples[-1][0]]
    if min(intervals) <= 0 or min(edges) < 0 or max(intervals + edges) > 0.35:
        return None
    return sum(math.dist(a[1:], b[1:]) for a, b in zip(samples, samples[1:]))


def summarize(events):
    tasks = defaultdict(lambda: defaultdict(list))
    faults = defaultdict(lambda: defaultdict(list))
    robot_ids = set()
    counts = Counter(event["event_type"] for event in events)
    covered = {kind for e in events if e["event_type"] == "coverage" for kind in e["covers"]}
    for event in events:
        kind = event["event_type"]
        if event.get("robot_id"):
            robot_ids.add(event["robot_id"])
        if event.get("task_id") and kind in TASK_EVENTS:
            tasks[event["task_id"]][kind].append(event)
        if event.get("fault_id"):
            faults[event["fault_id"]][kind].append(event)
    metrics = {label: (counts[kind] if counts[kind] or kind in covered else None)
               for kind, label in COUNTS.items()}
    samples = defaultdict(list)
    sample_clocks = defaultdict(set)

    def record(name, first, last):
        value = seconds(first, last)
        if value is not None:
            samples[name].append(value)
            sample_clocks[name].add(clock(first))
        elif first and last:
            diagnostics["incompatible_timestamps"] += 1

    outcomes = Counter()
    assignments = Counter()
    starts, ends = [], []
    diagnostics = Counter()
    post_fault = []
    sampled_paths = defaultdict(list)
    requested_robots = Counter()
    requested = [task for task in tasks.values() if task["request"]]
    for task in tasks.values():
        req = only(task["request"])
        if not task["request"]:
            diagnostics["orphan_task"] += 1
            continue
        end = only(task["terminal"])
        if len(task["terminal"]) > 1 or not req:
            diagnostics["ambiguous_task"] += 1
            end = None
        outcome = end["status"] if end else "unfinished"
        outcomes[outcome] += 1
        starts.append(req)
        ends.append(end)
        assignment, start = only(task["assigned"]), only(task["start"])
        robot = (assignment or req or {}).get("robot_id")
        if robot:
            requested_robots[robot] += 1
            distance = sampled_distance([e for e in events if e["event_type"] == "pose_sample"
                                         and e.get("task_id") == req["task_id"] and e.get("robot_id") == robot],
                                        req, end) if req else None
            if distance is not None:
                sampled_paths[robot].append(distance)
        goal = (end or {}).get("goal_uuid")
        if goal:
            action = [e for e in events if e.get("task_id") == end["task_id"] and e.get("goal_uuid") == goal]
            record("action_execution_s", only([e for e in action if e["event_type"] == "action_start"]),
                   only([e for e in action if e["event_type"] == "action_terminal"]))
        if assignment and assignment.get("robot_id"):
            assignments[assignment["robot_id"]] += 1
        for name, first, last in (
            ("request_to_assignment_s", req, assignment), ("queue_s", assignment, start),
            ("execution_s", start, end), ("completion_s", req, end),
            ("successful_completion_s", req, end if outcome == "success" else None),
            ("cancel_to_terminal_s", only(task["cancel_requested"]), end),
            ("cancel_to_stop_s", only(task["cancel_requested"]), only(task["stop_confirmed"])),
        ):
            record(name, first, last)
        if req and req.get("after_fault") in (True, "true"):
            post_fault.append(outcome == "success")
    for fault in faults.values():
        for name, first, last in (("fault_detection_s", "fault", "fault_detected"),
                                  ("recovery_s", "fault_detected", "recovered")):
            record(name, only(fault[first]), only(fault[last]))
    window = None
    if starts and all(starts) and all(ends) and len({clock(e) for e in starts + ends}) == 1:
        if all(seconds(a, b) is not None for a, b in zip(starts, ends)):
            window = max(e["timestamp"] for e in ends) - min(e["timestamp"] for e in starts)
    run_start = only([e for e in events if e["event_type"] == "run_start"])
    valid_starts = [e for e in starts if e and run_start and clock(e) == clock(run_start)]
    first_request = min(valid_starts, key=lambda e: e["timestamp"], default=None)
    metrics.update(readiness_s=seconds(run_start, first_request),
                   requests=len(requested), **{k: outcomes[k] for k in (*sorted(TERMINAL), "unfinished")},
                   success_rate=outcomes["success"] / len(requested) if requested else None,
                   post_fault_success_rate=mean(post_fault) if post_fault else None,
                   makespan_s=window, throughput_tasks_s=outcomes["success"] / window if window else None)
    if events[0]["evidence_type"] == "historical" and not requested:
        for key in ("requests", *TERMINAL, "unfinished"):
            metrics[key] = None
    robot_metrics = {}
    for robot in sorted(robot_ids):
        values = [e for e in events if e.get("robot_id") == robot]
        measures = {}
        for field in ("path_distance", "wait_duration", "active_duration"):
            reported = [e[field] for e in values if e["event_type"] == "robot_summary" and field in e]
            measures[field] = only(reported)
        if measures["path_distance"] is None and sampled_paths[robot] and len(sampled_paths[robot]) == requested_robots[robot]:
            measures["path_distance"] = sum(sampled_paths[robot])
        active_rows = [e for e in values if e["event_type"] == "robot_summary" and "active_duration" in e]
        active = measures.pop("active_duration")
        same_clock = bool(starts and starts[0] and len(active_rows) == 1 and clock(active_rows[0]) == clock(starts[0]))
        robot_metrics[robot] = dict(tasks=assignments.get(robot), requested_tasks=requested_robots.get(robot),
                                    sampled_path_tasks=len(sampled_paths[robot]), **measures,
                                    utilization=active / window if same_clock and window and active <= window else None)
    metrics["distribution_stddev"] = (pstdev(assignments.get(robot, 0) for robot in robot_ids)
                                      if len(robot_ids) == events[0]["robot_count"] and sum(assignments.values()) == len(requested)
                                      and requested else None)
    metrics["minimum_robot_distance"] = min(
        (e["minimum_robot_distance"] for e in events if "minimum_robot_distance" in e), default=None)
    for name in ("request_to_assignment_s", "queue_s", "execution_s", "completion_s",
                 "successful_completion_s", "cancel_to_terminal_s", "cancel_to_stop_s",
                 "fault_detection_s", "recovery_s", "action_execution_s"):
        if len(sample_clocks[name]) > 1:
            diagnostics["mixed_metric_timebases"] += 1
        metrics[name] = stats(samples[name] if len(sample_clocks[name]) <= 1 else [])
        metrics[name]["clock"] = next(iter(sample_clocks[name])) if len(sample_clocks[name]) == 1 else None
    return dict(metadata={k: events[0][k] for k in (*KEYS, "measurement_stage")}, metrics=metrics, robots=robot_metrics,
                clocks=sorted({clock(e) for e in events}), diagnostics=dict(diagnostics),
                verifications=[e for e in events if e["event_type"] == "verification"],
                duration_clock=starts[0]["clock_type"] if window is not None else None)


def main():
    from report import generate
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("inputs", nargs="+")
    parser.add_argument("--mapping", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--mode", choices=["measured", "fixture", "mock", "historical"], default="measured")
    args = parser.parse_args()
    mapping = json.loads(args.mapping.read_text()) if args.mapping else None
    runs = normalize(row for path in args.inputs for row in read(path, mapping))
    generate([summarize(run) for run in runs.values()], args.mode, args.out)


if __name__ == "__main__":
    main()
