"""Read the official RMF trajectory WebSocket on an explicit loopback port."""
import json
import math
import time
from itertools import count

from websockets.exceptions import WebSocketException
from websockets.sync.client import connect


def routes(response, fleet, robots, level):
    if not isinstance(response, dict) or response.get("response") != "trajectory":
        raise ValueError("expected a trajectory response")
    result = {robot: [] for robot in robots}
    for route in response["values"]:
        # fleet_name is present in current messages. An unidentified fleet
        # cannot safely be associated with a robot in the selected fleet.
        name = route["robot_name"]
        if route.get("fleet_name") != fleet or name not in result:
            continue
        points = [[x, y, level] for knot in route["segments"] for x, y, _ in [knot["x"]]
                  if math.isfinite(x) and math.isfinite(y)]
        if points:
            result[name].append(points)
    return result


def watch(monitor, args, stop):
    query = json.dumps({"request": "trajectory", "param": {
        "map_name": args.level, "duration": 60000, "trim": True,
    }})
    sequence = count()
    while not stop.is_set():
        try:
            with connect(f"ws://127.0.0.1:{args.trajectory_port}", open_timeout=2, close_timeout=1,
                         proxy=None) as ws:
                while not stop.is_set():
                    ws.send(query)
                    response = json.loads(ws.recv(timeout=2))
                    if response.get("response") == "trajectory":
                        now = time.monotonic()
                        monitor.apply({"type": "health", "key": "RMF Schedule WS", "at": now,
                                       "id": f"schedule:{next(sequence)}", "status": "RECEIVED"})
                    for robot, segments in routes(response, args.fleet, args.robots, args.level).items():
                        monitor.apply({"type": "schedule", "key": robot, "at": time.monotonic(),
                                       "id": f"schedule:{next(sequence)}", "segments": segments,
                                       "source": "RMF Schedule WebSocket · spline knots"})
                    stop.wait(1)
        except (OSError, ValueError, KeyError, TypeError, AttributeError, WebSocketException):
            monitor.apply({"type": "health", "key": "RMF Schedule WS", "at": time.monotonic(),
                           "id": f"schedule:{next(sequence)}", "status": "RETRYING"})
            stop.wait(2)
