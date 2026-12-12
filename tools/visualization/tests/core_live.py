"""Observe existing Fake scenario runners without adding commands to the dashboard."""
import argparse
import json
import os
import signal
import shutil
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
BASE = 7400 + 250 * 155


def unused_domain():
    sockets = []
    try:
        for port in range(BASE, BASE + 120):
            probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            sockets.append(probe)
            probe.bind(("0.0.0.0", port))
    finally:
        for probe in sockets:
            probe.close()


def wait_unused_domain():
    deadline = time.monotonic() + 6
    while True:
        try:
            unused_domain()
            return
        except OSError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(.2)


def stop(proc):
    # The runner owns this session. Signal its group even if the leader exited,
    # because a ros2 run wrapper can exit before its executable.
    try:
        os.killpg(proc.pid, signal.SIGINT)
    except ProcessLookupError:
        pass
    try:
        proc.wait(timeout=22)
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)
        proc.wait(timeout=5)


def run(args):
    wait_unused_domain()
    os.environ.update(ROS_DOMAIN_ID="155", ROS_AUTOMATIC_DISCOVERY_RANGE="LOCALHOST",
                      PYTHONDONTWRITEBYTECODE="1")
    for key in ("ROS_STATIC_PEERS", "ROS_DISCOVERY_SERVER", "ROS_LOCALHOST_ONLY",
                "FASTRTPS_DEFAULT_PROFILES_FILE", "FASTDDS_DEFAULT_PROFILES_FILE",
                "CYCLONEDDS_URI"):
        os.environ.pop(key, None)
    args.out.mkdir()
    source = args.source.read_text()
    if args.kind == "control":
        # The existing runner's only domain-specific behavior is its guard.
        source = source.replace('!= "154"', '!= "155"')
        options = ["--control-status", "--events-topic", "/benchmark/events", "--robots", "robot1"]
        graph = ROOT.parents[1] / "config/fake.graph.yaml"
        runner = args.out / "fake_probe.py"
        params = ["rmf", str(args.out), "viz-core", "local-verification", "viz-core"]
    elif args.kind == "l3":
        fixture = args.out / "runner"
        shutil.copytree(args.source.parent, fixture, ignore=shutil.ignore_patterns(
            "__pycache__", "evidence", "*.md", "test_*"))
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            relay_port = str(listener.getsockname()[1])
        for file in fixture.glob("*.py"):
            file.write_text(file.read_text().replace("153", "155").replace("18763", relay_port))
        runner = fixture / "verify_fake.sh"
        source = source.replace("153", "155").replace("18763", relay_port)
        source = source.replace("ros2 node list --no-daemon)",
                                "ros2 node list --no-daemon | awk '$0 != \"/repair_visualization_observer\"')")
        for package, executable in (("rmf_traffic_ros2", "rmf_traffic_schedule"),
                                    ("rmf_task_ros2", "rmf_task_dispatcher")):
            source = source.replace(f"ros2 run {package} {executable}",
                                    f'"$(ros2 pkg prefix {package})/lib/{package}/{executable}"')
        params = [str(args.out / "l3"), "concurrent"]
        options = ["--task-topic", "/l3_task_state_updates", "--fleet", "l3_fake", "--rmf-pose"]
        graph = fixture / "config/graph.yaml"
    else:
        source = source.replace("('141', 'LOCALHOST')", "('155', 'LOCALHOST')")
        source = source.replace(
            "probe = Probe()",
            """probe = Probe()
    from rclpy.qos import DurabilityPolicy, QoSProfile
    from std_msgs.msg import String
    state_pub = probe.node.create_publisher(
        String, '/repair_rmf/task_states',
        QoSProfile(depth=50, durability=DurabilityPolicy.TRANSIENT_LOCAL))
    originals = {}
    def relay_observed_state():
        for key, data in list(probe.tasks.items()):
            if data != originals.get(key):
                originals[key] = data
                state_pub.publish(String(data=json.dumps(data)))
    probe.node.create_timer(0.08, relay_observed_state)""")
        if args.trajectory_port:
            source = source.replace(
                "*(Node(package='repair_navigation'",
                f"""Node(package='rmf_visualization_schedule', executable='schedule_visualizer_node',
             parameters=[{{'port': {args.trajectory_port}, 'initial_map_name': 'L1'}}]),
        *(Node(package='repair_navigation'""")
            source = source.replace("count('process has finished cleanly') == 4",
                                    "count('process has finished cleanly') == 5")
        # Keep the verified runner's relative config and Probe imports.
        tests = ROOT.parents[1] / "tests"
        source = source.replace("str(HERE.parents[1] / 'tests')", repr(str(tests)))
        source = source.replace("HERE / 'adapter.py'", repr(str(args.source.with_name("adapter.py"))))
        runner = args.out / "verify.py"
        params = ["--scenario", args.scenario, "--evidence", str(args.out / "l2")]
        options = []
        graph = args.source.parent / "config/graph.yaml"
    runner.write_text(source)
    options += ["--graph", str(graph)]
    if args.trajectory_port:
        options += ["--trajectory-port", str(args.trajectory_port)]
    if args.map:
        options += ["--map", str(args.map)]
    if args.locations:
        options += ["--locations", str(args.locations)]
    processes = []
    try:
        server = subprocess.Popen(
            [sys.executable, str(ROOT / "serve.py"), "--mode", "live-fake",
             "--backend", "rmf", "--port", "0", *options],
            cwd=args.out, stdout=subprocess.PIPE, text=True, start_new_session=True,
        )
        processes.append(server)
        url = server.stdout.readline().strip().split(" · ")[-1]
        if not url.startswith("http://127.0.0.1:"):
            raise RuntimeError("observer startup failed")
        with (args.out / "runner.log").open("w") as stream:
            driver = subprocess.Popen(["bash" if args.kind == "l3" else sys.executable, str(runner), *params], cwd=args.out,
                                      stdout=stream, stderr=subprocess.STDOUT,
                                      start_new_session=True)
            processes.append(driver)
            deadline = time.monotonic() + 65
            seen = set()
            previous_xys = {}
            moved = set()
            while time.monotonic() < deadline:
                with urlopen(url + "/api/state", timeout=3) as response:
                    state = json.load(response)
                for robot in state["robots"]:
                    name = robot["name"]
                    if robot["participant"] and robot["participant"]["status"] == "REGISTERED":
                        seen.add(f"registered:{name}")
                    if robot["registration"]:
                        seen.add(f"fleet:{name}")
                    if robot["schedule"] and robot["schedule"]["segments"]:
                        seen.add(f"itinerary:{name}")
                    if robot["availability"] == "FRESH":
                        p = robot["pose"]
                        point = (p["x"], p["y"])
                        if previous_xys.setdefault(name, point) != point:
                            moved.add(name)
                if state["control"] and state["control"]["robots"]:
                    seen.add("control")
                if any(row["closed"] for row in state["lanes"]):
                    seen.add("closed-lanes")
                for task in state["task"]:
                    seen.add("task:" + task["status"])
                    if task["robot"]:
                        seen.add(f"assigned:{task['robot']}")
                if len([t for t in state["task"] if t["status"] in {"queued", "pending", "dispatched"}]):
                    seen.add("queue")
                if driver.poll() is not None:
                    break
                time.sleep(.10)
        print(json.dumps({"seen": sorted(seen), "moved": sorted(moved),
                          "runner_exit": driver.poll()}), flush=True)
        expected = {"assigned:robot1", "task:completed"}
        if args.kind == "control":
            expected.add("control")
        elif args.kind == "l3":
            expected |= {"assigned:robot2", "task:canceled", "queue"}
        elif args.scenario == "disjoint":
            expected.add("assigned:robot2")
        if args.trajectory_port:
            expected.add("itinerary:robot1")
        if args.scenario == "lane-closed":
            expected.add("closed-lanes")
        if args.browser:
            with (args.out / "chrome.stderr").open("w") as errors:
                chrome = subprocess.run([
                    "google-chrome", "--headless", "--disable-gpu", "--disable-background-networking",
                    "--disable-default-apps", "--no-first-run",
                    f"--user-data-dir={args.out / 'chrome'}", "--virtual-time-budget=3500",
                    "--dump-dom", f"--screenshot={args.out / 'dashboard.png'}", url,
                ], check=True, timeout=12, stdout=subprocess.PIPE, stderr=errors, text=True)
            assert "Schedule REGISTERED" in chrome.stdout and "completed" in chrome.stdout
            print("Chrome rendered actual RMF registration and terminal task data")
        assert driver.poll() == 0
        assert expected <= seen
        if args.kind != "l3":
            assert {"robot1"} <= moved
        if args.kind == "l2" and args.scenario == "disjoint":
            assert moved == {"robot1", "robot2"}
    finally:
        for proc in reversed(processes):
            stop(proc)
            if proc.stdout:
                proc.stdout.close()
        wait_unused_domain()

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("kind", choices=["control", "l2", "l3"])
    parser.add_argument("--source", required=True, type=lambda path: Path(path).resolve())
    parser.add_argument("--out", required=True, type=lambda path: Path(path).resolve())
    parser.add_argument("--scenario", choices=["disjoint", "lane-closed"], default="disjoint")
    parser.add_argument("--trajectory-port", type=int)
    parser.add_argument("--browser", action="store_true")
    parser.add_argument("--map", type=Path)
    parser.add_argument("--locations", type=Path)
    args = parser.parse_args()
    if args.trajectory_port and args.kind != "l2":
        parser.error("the Level 2 runner owns the isolated Schedule visualizer")
    run(args)


if __name__ == "__main__":
    main()
