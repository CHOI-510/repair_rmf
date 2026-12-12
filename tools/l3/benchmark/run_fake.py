"""Run S01 against an isolated, built cooperative and repair_rmf workspace."""
import argparse
import hashlib
import json
import os
import platform
import signal
import shutil
import socket
import subprocess
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path


def domain_preflight():
    # Fast DDS UDP domain ports, including multicast and unicast participants.
    base = 7400 + 250 * 154
    for table in ("/proc/net/udp", "/proc/net/udp6"):
        for line in Path(table).read_text().splitlines()[1:]:
            port = int(line.split()[1].rsplit(":", 1)[1], 16)
            if base <= port < base + 250:
                raise RuntimeError(f"domain 154 port already occupied: {port}")


def run(args, backend, config_id, config_files):
    run_id = f"s01-{backend}-{uuid.uuid4().hex[:12]}"
    out = args.out.resolve() / run_id
    out.mkdir(parents=True)
    config = args.rmf.resolve() / "config"
    snapshot = out / "config"
    snapshot.mkdir()
    for config_file in config_files:
        shutil.copyfile(config_file, snapshot / config_file.name)
    repo = Path(__file__).resolve().parent

    def git(*arguments):
        return subprocess.run(["git", "-C", str(repo), *arguments], capture_output=True,
                              text=True, check=False).stdout

    status = git("status", "--porcelain")
    if status:
        (out / "benchmark.diff").write_text(git("diff", "HEAD", "--", "."))
    env = dict(os.environ, ROS_DOMAIN_ID="154", ROS_AUTOMATIC_DISCOVERY_RANGE="LOCALHOST",
               ROS_STATIC_PEERS="", RMW_IMPLEMENTATION="rmw_fastrtps_cpp",
               FASTRTPS_DEFAULT_PROFILES_FILE=str(config / "fastdds_loopback.xml"),
               ROS_LOG_DIR=str(out / "ros"))
    for name in ("FASTDDS_DEFAULT_PROFILES_FILE", "ROS_LOCALHOST_ONLY", "ROS_DISCOVERY_SERVER",
                 "FASTDDS_ENVIRONMENT_FILE"):
        env.pop(name, None)
    cmd = [sys.executable, str(Path(__file__).resolve().with_name("fake_probe.py")),
           backend, str(out), run_id, args.source_sha, config_id]
    info = dict(run_id=run_id, start=datetime.now(timezone.utc).isoformat(), host=socket.gethostname(),
                software=dict(python=platform.python_version(), kernel=platform.release(),
                              ros=env.get("ROS_DISTRO"), rmw=env["RMW_IMPLEMENTATION"]),
                source_sha=args.source_sha, benchmark_sha=git("rev-parse", "HEAD").strip() or None,
                branch=git("branch", "--show-current").strip() or None,
                dirty=bool(status) if git("rev-parse", "HEAD") else None,
                domain=154, command=cmd,
                hypothesis="Both backends reach charge_B with equivalent Fake motion conditions.",
                scenario="S01", config_id=config_id, timeout_s=args.timeout, timing="wall monotonic seconds")
    code = 125
    try:
        deadline = time.monotonic() + 5
        while True:
            try:
                domain_preflight()
                break
            except RuntimeError:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(0.2)
        with (out / "stdout.log").open("w") as stdout, (out / "stderr.log").open("w") as stderr:
            proc = subprocess.Popen(cmd, cwd=out, env=env, stdout=stdout, stderr=stderr,
                                    start_new_session=True)
            try:
                code = proc.wait(timeout=args.timeout)
            except subprocess.TimeoutExpired:
                code = 124
                os.killpg(proc.pid, signal.SIGINT)
                try:
                    proc.wait(timeout=25)
                except subprocess.TimeoutExpired:
                    os.killpg(proc.pid, signal.SIGKILL)
                    proc.wait()
    except (OSError, RuntimeError) as error:
        info["error"] = str(error)
        print(f"{run_id}: {error}", file=sys.stderr)
    finally:
        info.update(exit_code=code, finish=datetime.now(timezone.utc).isoformat(),
                    outcome={0: "PASS", 124: "TIMEOUT", 125: "PREFLIGHT_FAILURE"}.get(code, "FAIL"))
        (out / "metadata.json").write_text(json.dumps(info, indent=2))
        print(f"{run_id} {info['outcome']}")
    return code


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scenario", choices=["S01"], default="S01")
    parser.add_argument("--backend", choices=["fsm", "rmf", "both"], default="both")
    parser.add_argument("--repeat", type=int, default=1)
    parser.add_argument("--timeout", type=float, default=100)
    parser.add_argument("--source-sha", required=True, help="RMF SHA + cooperative SHA")
    parser.add_argument("--rmf", type=Path, required=True, help="Pinned RMF source directory")
    parser.add_argument("--coop", type=Path, required=True, help="Pinned cooperative source directory")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    if args.repeat < 1 or args.timeout <= 0 or os.environ.get("ROS_DISTRO") != "jazzy":
        parser.error("positive repeat and timeout and sourced ROS Jazzy required")
    for package in ("repair_control", "repair_bringup", "repair_rmf"):
        subprocess.run(["ros2", "pkg", "prefix", package], check=True, stdout=subprocess.DEVNULL)
    digest = hashlib.sha256()
    sources = [(args.rmf, f"config/{file}") for file in
                       ("fake.graph.yaml", "fake.fleet.yaml", "fastdds_loopback.xml")] + [
                           (args.coop, "repair_common/config/locations.yaml"),
                           (args.coop, "repair_navigation/repair_navigation/fake_move_to_server.py"),
                       ]
    config_files = [root / name for root, name in sources]
    for path in config_files:
        digest.update(path.read_bytes())
    backends = ("fsm", "rmf") if args.backend == "both" else (args.backend,)
    codes = [run(args, backend, "s01-" + digest.hexdigest()[:16], config_files)
             for _ in range(args.repeat) for backend in backends]
    return next((code for code in codes if code), 0)


if __name__ == "__main__":
    sys.exit(main())
