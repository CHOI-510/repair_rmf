#!/usr/bin/env python3
"""진단: executor 가 잠깐 멈추면 TF backlog 때문에 tf_stale 이 나오는가 (sim_tf_e2e 의 Fake world 사용).

PoC 2 의 순간 tf_stale 에 대한 '가설 A' 가 코드상 가능한지만 본다. Isaac 원인 확정이 아니다.
사용: (env_poc.sh, install source) tf_backlog_repro.py
"""
import subprocess
import sys
import time
from pathlib import Path

import rclpy

from repair_rmf import tf_pose

world = subprocess.Popen([sys.executable, str(Path(__file__).with_name('sim_tf_e2e.py')), 'world'])
rclpy.init()
node = rclpy.create_node('tf_backlog_repro')
state = tf_pose.attach(node, 'robot1', require_odom=True)


def spin(seconds, seen):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        rclpy.spin_once(node, timeout_sec=0.01)
        reason = state.stale_reason()
        if not seen or seen[-1] != reason:
            seen.append(reason)


try:
    spin(5.0, [])
    for stall in (0.0, 0.1, 0.5, 1.0):
        time.sleep(stall)
        seen = []
        spin(2.0, seen)
        age = None if state.stamp is None else state.clock - state.stamp
        print(f'stall={stall:.1f}s reasons={[r or "fresh" for r in seen]} final_age={age:.3f}', flush=True)
finally:
    world.terminate()
    world.wait(timeout=10)
    node.destroy_node()
    rclpy.try_shutdown()
