#!/usr/bin/env python3
"""협동3 관제의 rmf 위치 소스(tf)를 관측만 한다. RMF 요청 · 이동 명령은 보내지 않는다. 인자: 관측 초."""
import sys
import time

import rclpy
from rclpy.callback_groups import ReentrantCallbackGroup
from repair_control.rmf_backend import RmfIo

rclpy.init()
node = rclpy.create_node('control_tf_probe')
node.cb = ReentrantCallbackGroup()
node.robots = {'robot1': None}
io = RmfIo(node, 'tf')
last, end = None, time.monotonic() + float(sys.argv[1])
while time.monotonic() < end:
    rclpy.spin_once(node, timeout_sec=0.05)
    pose = io.pose('robot1')
    state = io._tf['robot1'].stale_reason() or 'fresh'
    if state != last:
        last = state
        print(f'{time.time():.2f} control {state} pose={pose}', flush=True)
rclpy.shutdown()
