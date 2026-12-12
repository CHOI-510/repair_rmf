"""Read publisher evidence in its original categories and avoid derived metrics."""
import csv
import json
import math


def benchmark(path):
    if not path:
        return None
    metrics = path / "metrics.json" if path.is_dir() else path
    result = json.loads(metrics.read_text()) if metrics.suffix == ".json" else {}
    if not isinstance(result, dict):
        raise ValueError("expected Benchmark JSON object")
    if "metrics" in result and "metadata" in result:
        result = {"runs": [result]}
    if "runs" in result and not all(isinstance(run, dict) for run in result["runs"]):
        raise ValueError("expected Benchmark run objects")
    if metrics.name == "manifest.json":
        result = {"manifest": manifest_rows(result)}
    elif any("metrics" not in run or "metadata" not in run for run in result.get("runs", [])):
        raise ValueError("expected Benchmark metrics.json or manifest.json")
    comparison = metrics if metrics.suffix == ".csv" else metrics.with_name("comparison.csv")
    if comparison.exists():
        with comparison.open(newline="") as stream:
            rows = list(csv.DictReader(stream))
            keys = ("scenario_id", "environment", "evidence_type", "metric", "verdict",
                    "fsm_n", "fsm_mean", "rmf_n", "rmf_mean")
            if rows and not set(keys) <= rows[0].keys():
                raise ValueError("expected Codex 4 comparison.csv")
            result["comparison"] = [{key: row[key] for key in keys} for row in rows]
    if path.is_dir() and (path / "manifest.json").is_file():
        result["manifest"] = manifest_rows(json.loads((path / "manifest.json").read_text()))
    return result


def manifest_rows(manifest):
    keys = ("series", "run_id", "scenario", "outcome", "exit_code")
    return [{key: row.get(key) for key in keys} for row in manifest["runs"]]


def evidence_event(row, received=None):
    """Adapt the Codex 4 schema or a dashboard event carried as JSON."""
    if not isinstance(row, dict):
        raise ValueError("expected event object")
    if "type" in row:
        kind = row["type"]
        if received is not None and kind not in {"notice", "traffic", "zone", "equipment", "level"}:
            raise ValueError("live event stream cannot replace pose, task or lane snapshots")
        event = dict(row)
        if not isinstance(event.get("id"), str) or not isinstance(event.get("key"), str):
            raise ValueError("missing normalized event id or key")
    else:
        version = row.get("schema_version", 1)
        if version not in {1, "1"}:
            raise ValueError("unsupported evidence schema_version")
        label = row["event_type"]
        kind = ("traffic" if label in {"negotiation", "yield", "wait_start", "reroute"}
                else "zone" if label in {"zone_lock", "zone_unlock"} else "notice")
        status = {"yield": "YIELDING", "wait_start": "WAITING",
                  "zone_lock": "LOCKED", "zone_unlock": "RELEASED"}.get(label, label)
        subject = row.get("robot_id") or row.get("task_id") or row.get("fault_id") or label
        event = {
            "type": kind, "key": str(row.get("zone_id") or subject), "status": status,
            "source": row.get("evidence_type") or "event collector",
            "detail": row.get("failure_reason") or row.get("status"),
            "id": ":".join(str(part) for part in (
                row.get("run_id"), row.get("clock_epoch", 0),
                row.get("event_id") or (label, subject, row.get("timestamp")))),
            "at": float(row["timestamp"]) if received is None else received,
        }
    if received is not None:
        reported = row.get("at") if "type" in row else row.get("timestamp")
        if reported is not None:
            event["source_stream"] = str(row.get("run_id") or row.get("source") or "event stream")
            stamp = float(reported)
            if not math.isfinite(stamp):
                raise ValueError("expected a finite event source time")
            event["source_order"] = (int(row.get("clock_epoch", 0)), stamp)
        event["source_at"] = event.get("at") if "type" in row else row.get("timestamp")
        event["at"] = received
    return event
