#!/usr/bin/env python3
"""Local, read-only dashboard server."""
import argparse
import json
import math
import os
import re
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Event, Thread
from urllib.parse import urlsplit

from assets import load_graph, load_map, load_locations
from input_formats import benchmark
from events import Monitor, load_recording

ROOT = Path(__file__).resolve().parent
REPO = ROOT.parent.parent


def serve(args):
    monitor = Monitor(args.mode, load_recording(args.recording) if args.recording else (), args.speed, args.robots)
    graph = load_graph(args.graph)
    if args.level not in graph["levels"]:
        raise ValueError(f"level {args.level} absent from graph")
    map_info, png = load_map(args.map) if args.map else (None, None)
    benchmark_result = benchmark(args.benchmark)

    config = {
        "graph": graph, "map": map_info, "locations": load_locations(args.locations), "level": args.level, "mode": args.mode,
        "backend": args.backend, "provenance": args.provenance, "fleet": args.fleet,
        "graph_status": "Temporary Fake graph" if args.graph == REPO / "config/fake.graph.yaml"
        or args.mode in {"fixture", "live-fake"} else "Operator-supplied graph · alignment unverified here",
    }
    endpoints = {
        "/": ("text/html; charset=utf-8", (ROOT / "dashboard/index.html").read_bytes()),
        "/app.js": ("text/javascript; charset=utf-8", (ROOT / "dashboard/app.js").read_bytes()),
        "/style.css": ("text/css; charset=utf-8", (ROOT / "dashboard/style.css").read_bytes()),
    }
    if png:
        endpoints["/map.png"] = ("image/png", png)
    json_endpoints = {"/api/config": config, "/api/benchmark": benchmark_result}

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            route = urlsplit(self.path).path
            if route in endpoints:
                mime, body = endpoints[route]
            elif route in json_endpoints or route == "/api/state":
                value = (monitor.snapshot(time.monotonic()) if route == "/api/state"
                         else json_endpoints[route])
                mime, body = "application/json", json.dumps(value, allow_nan=False).encode()
            else:
                self.send_error(404)
                return
            self.send_response(200)
            self.send_header("Content-Type", mime)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy",
                             "default-src 'self'; img-src 'self'; frame-ancestors 'none'")
            self.end_headers()
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

        def setup(self):
            super().setup()
            self.connection.settimeout(2)

        def log_message(self, *_):
            pass

    with HTTPServer(("127.0.0.1", args.port), Handler) as http:
        print(f"{args.mode} · http://127.0.0.1:{http.server_port}", flush=True)
        if not args.mode.startswith("live"):
            http.serve_forever()
            return
        # Initialize only after the domain and discovery settings have been constrained.
        os.environ["ROS_DOMAIN_ID"] = str(args.domain)
        os.environ["ROS_AUTOMATIC_DISCOVERY_RANGE"] = "LOCALHOST"
        os.environ.pop("ROS_LOCALHOST_ONLY", None)
        for name in ("ROS_STATIC_PEERS", "ROS_DISCOVERY_SERVER", "CYCLONEDDS_URI",
                     "FASTRTPS_DEFAULT_PROFILES_FILE", "FASTDDS_DEFAULT_PROFILES_FILE"):
            if os.environ.get(name):
                raise ValueError(f"remove {name} from the dedicated observer shell")
        import rclpy
        from rclpy.executors import ExternalShutdownException
        from ros_input import attach

        rclpy.init(args=[])
        node = rclpy.create_node("repair_visualization_observer")
        worker = Thread(target=http.serve_forever)
        stop = Event()
        schedule_worker = None
        try:
            attach(node, monitor, args)
            if args.trajectory_port:
                from schedule_input import watch
                schedule_worker = Thread(target=watch, args=(monitor, args, stop))
                schedule_worker.start()
            worker.start()
            try:
                rclpy.spin(node)
            except ExternalShutdownException:
                pass
        finally:
            if worker.is_alive():
                http.shutdown()
                worker.join()
            stop.set()
            if schedule_worker is not None:
                schedule_worker.join()
            node.destroy_node()
            rclpy.try_shutdown()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["fixture", "replay", "live-fake", "live-isaac"],
                        default="fixture")
    parser.add_argument("--port", type=int, default=8155)
    parser.add_argument("--domain", type=int, default=155, help="live ROS domain (본체 Fake 통합은 141)")
    parser.add_argument("--speed", type=float, default=1)
    parser.add_argument("--recording", type=Path)
    parser.add_argument("--benchmark", type=Path)
    parser.add_argument("--trajectory-port", type=int)
    parser.add_argument("--map", type=Path)
    parser.add_argument("--locations", type=Path)
    parser.add_argument("--control-status", action="store_true")
    parser.add_argument("--rmf-pose", action="store_true", help="explicit Fake model pose fallback")
    parser.add_argument("--pose-topic", action="append", default=[], type=lambda value: value.split("=", 1),
                        metavar="ROBOT=/TOPIC")
    parser.add_argument("--task-topic", default="/repair_rmf/task_states")
    parser.add_argument("--events-topic")
    parser.add_argument("--graph", type=Path)
    parser.add_argument("--level", default="L1")
    parser.add_argument("--fleet", default="repair")
    parser.add_argument("--robots", nargs="+", default=["robot1", "robot2"])
    parser.add_argument("--backend", choices=["fsm", "rmf", "unknown"])
    parser.add_argument("--provenance", choices=["fixture", "historical-fake", "historical-isaac",
                                                  "historical-unknown"])
    args = parser.parse_args()
    if args.rmf_pose and (args.mode != "live-fake" or args.pose_topic):
        parser.error("--rmf-pose requires live-fake and excludes --pose-topic")
    if args.pose_topic and args.mode != "live-fake":
        parser.error("--pose-topic requires live-fake; Isaac uses namespaced TF")
    if any(len(item) != 2 or item[0] not in args.robots for item in args.pose_topic):
        parser.error("--pose-topic expects a configured ROBOT=/TOPIC")
    topics = [args.task_topic, *[item[1] for item in args.pose_topic]]
    if args.events_topic:
        topics.append(args.events_topic)
    if any(not re.fullmatch(r"/[a-zA-Z0-9_/]+", topic) for topic in topics):
        parser.error("ROS topic overrides must be absolute topic names")
    if not math.isfinite(args.speed) or args.speed <= 0:
        parser.error("--speed must be positive")
    if args.trajectory_port is not None and (not args.mode.startswith("live")
                                             or not 1 <= args.trajectory_port <= 65535):
        parser.error("--trajectory-port requires live mode and a valid loopback port")
    if args.mode == "replay" and not args.recording:
        parser.error("replay requires --recording")
    if args.mode != "replay" and (args.recording or args.provenance):
        parser.error("--recording and --provenance are replay options")
    if args.mode == "fixture":
        args.recording = ROOT / "fixtures/demo.jsonl"
        args.provenance = "fixture"
        args.backend = args.backend or "rmf"
    if args.mode == "live-isaac" and (not args.map or not args.graph):
        parser.error("live-isaac requires an explicit --map and --graph")
    args.provenance = args.provenance or {
        "replay": "historical-unknown", "live-fake": "live-fake", "live-isaac": "live-isaac",
    }[args.mode]
    args.backend = args.backend or "unknown"
    args.graph = (args.graph or (ROOT / "fixtures/demo.graph.yaml" if args.mode == "fixture"
                                 or args.provenance == "fixture" else REPO / "config/fake.graph.yaml")).resolve()
    if args.mode == "fixture" and args.map:
        parser.error("fixture uses synthetic coordinates; use replay for explicit map/graph pairing")
    try:
        serve(args)
    except KeyboardInterrupt:
        pass
    except (OSError, ValueError, KeyError, ImportError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
