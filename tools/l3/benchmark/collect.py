"""Collect JSON benchmark events from a ROS String topic without publishing commands."""
import argparse
import json
import time
from pathlib import Path

from benchmark import normalize


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--metadata", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--topic", default="/benchmark/events")
    parser.add_argument("--seconds", type=float, default=120)
    args = parser.parse_args()
    if args.seconds <= 0:
        parser.error("seconds must be positive")
    metadata = json.loads(args.metadata.read_text())
    if any(metadata.get(key) in ("", None) for key in
           ("run_id", "scenario_id", "source_sha", "config_id", "backend", "robot_count")):
        parser.error("fill in the metadata template before collection")
    metadata.update(schema_version=1, environment="isaac", evidence_type="isaac")
    import rclpy
    from rclpy.qos import qos_profile_sensor_data
    from std_msgs.msg import String

    rclpy.init()
    node = rclpy.create_node("benchmark_passive_collector")
    try:
        with args.out.open("x", buffering=1) as stream:
            def receive(message):
                try:
                    row = {**json.loads(message.data), **metadata}
                    row["received_wall_unix_s"] = time.time()
                    normalize([row])
                except (ValueError, TypeError, KeyError) as error:
                    node.get_logger().error(f"invalid benchmark event: {error}")
                    return
                print(json.dumps(row, ensure_ascii=False), file=stream)

            node.create_subscription(String, args.topic, receive, qos_profile_sensor_data)
            deadline = time.monotonic() + args.seconds
            while rclpy.ok() and time.monotonic() < deadline:
                rclpy.spin_once(node, timeout_sec=min(0.2, max(0.0, deadline - time.monotonic())))
    finally:
        node.destroy_node()
        rclpy.try_shutdown()


if __name__ == "__main__":
    main()
