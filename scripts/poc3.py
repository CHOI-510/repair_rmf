#!/usr/bin/env python3
"""PoC 3 preflight 와 이동 · 취소 판정. 읽기 전용이다: goal · RMF 요청 · cmd_vel 을 보내지 않는다.

이동 요청은 사람이 기존 관제(/robot/summon 등)로 낸다. 이 도구는 옆에서 관측해 판정한다.
  poc3.py preflight --graph <nav graph> --measured <measured.json> --out <dir>  # 진단용
  GPU 사전 점검은 scripts/verify_poc3.py preflight 사용
  poc3.py watch --mode move|cancel --target X Y YAW --out <dir>
종료 코드 0 = PASS, 1 = FAIL 또는 UNVERIFIED. UNVERIFIED 면 예약 · 인터락을 풀지 않는다.
measured.json = {"<waypoint>": [x, y], ...}  (시뮬레이션 장면에서 실측한 값만)
source: ROS, repair_rmf install, scripts/env_poc.sh
"""
import argparse
import json
import math
import os
import sys
import time
from pathlib import Path

LIFECYCLE = ('map_server', 'amcl', 'controller_server', 'planner_server', 'bt_navigator',
             'velocity_smoother', 'collision_monitor')
ACTIVE, SUCCEEDED, CANCELED = (1, 2, 3), 4, 5
POS_TOL_M, YAW_TOL_RAD, MIN_TRAVEL_M, HOLD_SEC = 0.2, 0.25, 0.2, 3.0   # 도착 허용치는 미실측


def graph_gate(graph: dict, measured: dict, tol=0.05) -> list:
    """실측과 대응하지 않는 graph waypoint 이름. 비어 있어야 통과."""
    bad = []
    for level in graph['levels'].values():
        for i, v in enumerate(level['vertices']):
            name = (v[2] if len(v) > 2 else {}).get('name') or f'#{i}'
            m = measured.get(name)
            if m is None or math.dist((v[0], v[1]), m[:2]) > tol:
                bad.append(name)
    return bad


def judge(mode: str, ev: dict) -> dict:
    """ev: task_status, goals{uuid: status}, success, start, end, target, still, held."""
    goals = ev.get('goals') or {}
    checks = {
        'one_new_goal': len(goals) == 1,
        'fresh_still_pose': bool(ev.get('still')),
    }
    status = next(iter(goals.values()), None)
    if mode == 'move':
        start, end, (x, y, yaw) = ev.get('start'), ev.get('end'), ev['target']
        checks.update({
            'task_completed': ev.get('task_status') == 'completed',
            'action_succeeded': status == SUCCEEDED and ev.get('success') is True,
            'pose_moved': bool(start and end) and math.dist(start[:2], end[:2]) >= MIN_TRAVEL_M,
            'arrived': bool(end) and math.dist(end[:2], (x, y)) <= POS_TOL_M
            and abs(math.remainder(end[2] - yaw, 2 * math.pi)) <= YAW_TOL_RAD,
        })
    else:
        checks.update({
            'task_canceled': ev.get('task_status') in ('canceled', 'killed'),
            'action_canceled': status == CANCELED,
            'no_further_motion': bool(ev.get('held')),
        })
    if all(checks.values()):
        verdict = 'PASS'
    elif ev.get('task_status') is None or status in (None, *ACTIVE) or not ev.get('still'):
        verdict = 'UNVERIFIED'        # 종결이나 정지를 모른다 → 예약 유지
    else:
        verdict = 'FAIL'
    return {'mode': mode, 'verdict': verdict, 'keep_reservation': not (checks['fresh_still_pose'] and status
                                                                     not in (None, *ACTIVE)), 'checks': checks}


class Observer:
    def __init__(self):
        import rclpy
        from action_msgs.msg import GoalStatusArray
        from rclpy.action import ActionClient
        from rclpy.qos import DurabilityPolicy, QoSProfile
        from repair_interfaces.action import MoveTo
        from repair_rmf import tf_pose
        from std_msgs.msg import String

        if (os.environ.get('ROS_DOMAIN_ID'), os.environ.get('ROS_AUTOMATIC_DISCOVERY_RANGE')) != ('141', 'LOCALHOST'):
            raise SystemExit('source scripts/env_poc.sh first')
        rclpy.init(args=[])
        self.rclpy, self.node = rclpy, rclpy.create_node('repair_rmf_poc3_observer')
        latched = QoSProfile(depth=50, durability=DurabilityPolicy.TRANSIENT_LOCAL)
        self.tf = tf_pose.attach(self.node, 'robot1', require_odom=True)
        self.tasks, self.goals = {}, {}
        self.node.create_subscription(String, '/repair_rmf/task_states', self.on_task, latched)
        self.node.create_subscription(GoalStatusArray, '/robot1/move_to/_action/status', self.on_goals, latched)
        self.action = ActionClient(self.node, MoveTo, '/robot1/move_to')

    def on_task(self, msg):
        data = json.loads(msg.data)
        self.tasks[data['booking']['id']] = data.get('status')

    def on_goals(self, msg):
        for s in msg.status_list:
            self.goals[bytes(s.goal_info.goal_id.uuid)] = s.status

    def spin(self, seconds=0.05):
        end = time.monotonic() + seconds
        while True:
            self.rclpy.spin_once(self.node, timeout_sec=0.02)
            if time.monotonic() >= end:
                return

    def still(self, seconds=1.0):
        """seconds 동안 최신 pose · odom 속도가 정지였으면 마지막 pose, 아니면 None."""
        start, end = self.tf.get(), time.monotonic() + seconds
        while start and time.monotonic() < end:
            self.spin()
            now = self.tf.get()
            if (not now or self.tf.moving() or math.dist(start[:2], now[:2]) > 0.02
                    or abs(math.remainder(now[2] - start[2], 2 * math.pi)) > 0.05):
                return None
        return start

    def call(self, srv_type, name, request, seconds=3.0):
        client = self.node.create_client(srv_type, name)
        try:
            if not client.wait_for_service(timeout_sec=seconds):
                return None
            future = client.call_async(request)
            self.rclpy.spin_until_future_complete(self.node, future, timeout_sec=seconds)
            return future.result() if future.done() else None
        finally:
            self.node.destroy_client(client)


def preflight(obs, args) -> dict:
    import yaml
    from lifecycle_msgs.srv import GetState

    first = None
    end = time.monotonic() + args.seconds
    while time.monotonic() < end:
        obs.spin()
        first = first if first is not None else obs.tf.clock
    measured = json.loads(args.measured.read_text()) if args.measured else {}
    unmeasured = graph_gate(yaml.safe_load(args.graph.read_text()), measured)
    states = {}
    for name in LIFECYCLE:
        reply = obs.call(GetState, f'/robot1/{name}/get_state', GetState.Request())
        states[name] = reply.current_state.label if reply else 'unreachable'
    obs.spin(2.0)        # 서비스 대기 중 밀린 TF 를 비운 뒤 판정 (안 그러면 가짜 tf_stale)
    reason = obs.tf.stale_reason()
    gates = {
        'clock_advancing': first is not None and obs.tf.clock > first,
        'single_clock_publisher': obs.node.count_publishers('/clock') == 1,
        'pose_and_odom_fresh': reason == '',
        'stationary': obs.still() is not None,
        'move_to_server': obs.action.server_is_ready(),
        'no_active_goal': not any(s in ACTIVE for s in obs.goals.values()),
        'nav2_lifecycle_active': all(v == 'active' for v in states.values()),
        'task_state_relay': obs.node.count_publishers('/repair_rmf/task_states') > 0,
        'rmf_task_api': obs.node.count_subscribers('/task_api_requests') > 0,
        'graph_measured': not unmeasured,
    }
    return {'verdict': 'BLOCKED', 'gates': gates,
            'blocker': 'Use verify_poc3.py preflight for reviewed scene and waypoint evidence',
            'stale_reason': reason, 'lifecycle': states, 'unmeasured_waypoints': unmeasured}


def watch(obs, args) -> dict:
    from repair_interfaces.action import MoveTo

    startup_deadline = time.monotonic() + min(10.0, args.timeout)
    obs.spin(2.0)                                    # latched 이력을 먼저 받는다
    start = None
    while start is None and time.monotonic() < startup_deadline:
        obs.spin()
        start = obs.still()
    if start is None:
        evidence = {'target': args.target, 'start': None, 'still': False}
        return {**judge(args.mode, evidence), 'evidence': evidence,
                'blocker': 'stationary_start_pose_unverified'}
    old_goals, old_tasks = set(obs.goals), set(obs.tasks)
    print('READY: 이제 요청을 내라', file=sys.stderr, flush=True)
    end = time.monotonic() + args.timeout
    goals, task_status, pose = {}, None, None
    while time.monotonic() < end:
        obs.spin(0.1)
        goals = {k: v for k, v in obs.goals.items() if k not in old_goals}
        new = [v for k, v in obs.tasks.items() if k not in old_tasks]
        task_status = new[-1] if new else None
        if task_status in ('completed', 'failed', 'canceled', 'killed') and goals \
                and not any(s in ACTIVE for s in goals.values()):
            pose = obs.still()
            if pose:
                break
    held, known = False, set(obs.goals)
    if pose:                                          # 종결 뒤에도 새 goal · 움직임이 없어야 한다
        later = obs.still(HOLD_SEC)
        held = later is not None and set(obs.goals) == known and math.dist(pose[:2], later[:2]) <= 0.02
    success = None
    if len(goals) == 1 and next(iter(goals.values())) == SUCCEEDED:
        request = MoveTo.Impl.GetResultService.Request()
        request.goal_id.uuid = list(next(iter(goals)))
        reply = obs.call(MoveTo.Impl.GetResultService, '/robot1/move_to/_action/get_result', request)
        success = reply.result.success if reply else None
    evidence = {'task_status': task_status, 'goals': {k.hex(): v for k, v in goals.items()}, 'success': success,
                'start': start, 'end': pose, 'target': args.target, 'still': pose is not None and held, 'held': held}
    return {**judge(args.mode, evidence), 'evidence': evidence}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest='command', required=True)
    p = sub.add_parser('preflight')
    p.add_argument('--graph', type=Path, required=True)
    p.add_argument('--measured', type=Path)
    p.add_argument('--seconds', type=float, default=10.0)
    w = sub.add_parser('watch')
    w.add_argument('--mode', choices=('move', 'cancel'), required=True)
    w.add_argument('--target', type=float, nargs=3, required=True, metavar=('X', 'Y', 'YAW'))
    w.add_argument('--timeout', type=float, default=120.0)
    for s in (p, w):
        s.add_argument('--out', type=Path, required=True)
    args = parser.parse_args()
    obs = Observer()
    try:
        result = preflight(obs, args) if args.command == 'preflight' else watch(obs, args)
    finally:
        obs.node.destroy_node()
        obs.rclpy.try_shutdown()
    args.out.mkdir(parents=True, exist_ok=True)
    name = args.command if args.command == 'preflight' else f'watch-{args.mode}'
    text = json.dumps(result, indent=2)
    (args.out / f'{name}.json').write_text(text + '\n')
    print(text)
    return 0 if result['verdict'] == 'PASS' else 1


if __name__ == '__main__':
    sys.exit(main())
