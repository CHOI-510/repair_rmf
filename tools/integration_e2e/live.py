"""ROS observers for the Fake smoke cycle and the real control cancellation service."""
import json
import math
import os
from pathlib import Path
import signal
from subprocess import Popen, STDOUT, TimeoutExpired
import sys
import time

from action_msgs.msg import GoalStatus, GoalStatusArray
from geometry_msgs.msg import PoseWithCovarianceStamped
import rclpy
from rclpy.qos import DurabilityPolicy, QoSProfile
from repair_interfaces.action import MoveTo
from repair_interfaces.msg import ItemRequest, SystemStatus, TaskState
from repair_interfaces.srv import TaskCancel, WorkRequest
from std_msgs.msg import String
from unique_identifier_msgs.msg import UUID
import yaml

ACTIVE = {GoalStatus.STATUS_ACCEPTED, GoalStatus.STATUS_EXECUTING, GoalStatus.STATUS_CANCELING}
TERMINAL = {'completed', 'failed', 'canceled', 'killed'}


class Probe:
    def __init__(self, out):
        self.node = rclpy.create_node('integration_e2e_probe')
        self.status = None
        self.pose = None
        self.pose_still_since = self.pose_sample_at = 0.0
        self.goals = {}
        self.bookings = {}
        self.trace = (out / 'observations.jsonl').open('w', buffering=1)
        self.node.create_subscription(SystemStatus, '/control/status', self.on_status, 10)

    def record(self, event, **data):
        self.trace.write(json.dumps(dict(event=event, t=time.monotonic(), **data)) + '\n')

    def on_status(self, msg):
        self.status = msg
        self.record('control', reservations=self.reservations(),
                    tasks={task.task_id: task.state for task in msg.tasks})

    def reservations(self):
        return {place.name: place.robot_id for place in self.status.locations if place.robot_id}

    def wait(self, predicate, description, timeout=35):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            rclpy.spin_once(self.node, timeout_sec=0.05)
            if value := predicate():
                return value
        raise TimeoutError(description)

    def task_state(self, task_id, state):
        return self.status and any(t.task_id == task_id and t.state == state for t in self.status.tasks)

    def call(self, client, request):
        if not client.wait_for_service(timeout_sec=15):
            raise TimeoutError(client.srv_name)
        pending = client.call_async(request)
        self.wait(pending.done, client.srv_name)
        result = pending.result()
        assert result.accepted, result.message
        return result

    def watch_motion(self):
        latched = QoSProfile(depth=50, durability=DurabilityPolicy.TRANSIENT_LOCAL)
        self.node.create_subscription(GoalStatusArray, '/robot1/move_to/_action/status', self.on_goal, latched)
        self.node.create_subscription(String, '/repair_rmf/task_states', self.on_booking, latched)
        self.node.create_subscription(PoseWithCovarianceStamped, '/robot1/amcl_pose', self.on_pose, 10)

    def on_goal(self, msg):
        self.goals.update({bytes(s.goal_info.goal_id.uuid).hex(): s.status for s in msg.status_list})
        self.record('action', goals=self.goals)
        assert sum(value in ACTIVE for value in self.goals.values()) <= 1, self.goals

    def on_booking(self, msg):
        data = json.loads(msg.data)
        self.bookings[data['booking']['id']] = data['status']
        self.record('rmf', bookings=self.bookings)

    def on_pose(self, msg):
        p = msg.pose.pose.position
        xy = (p.x, p.y)
        self.pose_sample_at = time.monotonic()
        if self.pose is None or math.dist(xy, self.pose) > 0.03:
            self.pose_still_since = self.pose_sample_at
        self.pose = xy
        self.record('pose', xy=self.pose)


def smoke(probe):
    probe.wait(lambda: probe.task_state('T001', TaskState.SUCCESS), 'T001 SUCCESS', 405)

    def released():
        robots = {r.robot_id: r for r in probe.status.robots}
        reservations = probe.reservations()
        return bool(robots) and all(
            not r.task_id and r.state == r.CHARGING and r.location.startswith('charge_')
            and reservations.get(r.location) == rid
            for rid, r in robots.items()
        ) and len(reservations) == len(robots)

    probe.wait(released, 'only charger reservations remain', 10)


def cancel(probe, out, launch, mode):
    # Two endpoints from the checked-out Fake config. Used only in this container.
    locations = yaml.safe_load(Path('/coop/repair_common/config/locations.yaml').read_text())['locations']
    names = ('charge_A', 'stock')
    graph = {'building_name': 'qa_fake', 'doors': {}, 'levels': {'L1': {
        'vertices': [[locations[name]['x'], locations[name]['y'],
                      dict(name=name, **({'is_charger': True} if i == 0 else {}))]
                     for i, name in enumerate(names)],
        'lanes': [[0, 1, {}], [1, 0, {}]],
    }}}
    graph_path = out / 'cancel.fake.graph.yaml'
    graph_path.write_text(yaml.safe_dump(graph))
    from ament_index_python.packages import get_package_prefix, get_package_share_directory

    def executable(package, name):
        return str(Path(get_package_prefix(package)) / 'lib' / package / name)

    fleet = Path(get_package_share_directory('repair_rmf')) / 'config/fake.fleet.yaml'
    probe.watch_motion()
    benchmark = dashboard = None
    flags = []
    if mode == 'benchmark':
        from connections import Benchmark

        benchmark = Benchmark(probe, out)
        flags = ['-p', 'benchmark_events:=true']
    if mode == 'dashboard':
        from connections import Dashboard

        dashboard = Dashboard(probe, out, launch, graph_path)
    request = probe.node.create_client(WorkRequest, '/work/request')
    cancel_request = probe.node.create_client(TaskCancel, '/work/cancel')
    result_service = probe.node.create_client(MoveTo.Impl.GetResultService, '/robot1/move_to/_action/get_result')
    launch('fake', 'ros2', 'launch', 'repair_bringup', 'pc_a.launch.py', 'use_fake:=true', 'robots:=robot1')
    launch('schedule', executable('rmf_traffic_ros2', 'rmf_traffic_schedule'))
    launch('relay', executable('repair_rmf', 'task_state_relay'))
    launch('control', 'python3', '/qa/control_ready.py', '--ros-args',
           '-p', 'move_backend:=rmf', '-p', 'robots:=robot1', '-p', f'db_path:={out}/control.db', *flags)
    launch('adapter', executable('repair_rmf', 'adapter'), '--ros-args',
           '-p', f'graph_file:={graph_path}', '-p', f'fleet_file:={fleet}',
           '-p', 'server_uri:=ws://127.0.0.1:7878/_internal', '-p', 'goal_timeout_sec:=75.0', *flags)
    probe.wait(lambda: 'DIRECT_TASKS enabled' in (out / 'adapter.log').read_text(), 'RMF enrollment')
    def ready():
        return (probe.pose and probe.status and request.service_is_ready()
                and result_service.service_is_ready()
                and 'QA_CONTROL_RMF_READY' in (out / 'control.log').read_text()
                and probe.node.count_subscribers('/task_api_requests') >= 1
                and probe.node.count_publishers('/task_api_responses') >= 1
                and probe.node.count_publishers('/repair_rmf/task_states') >= 1
                and any(r.robot_id == 'robot1' and r.state == r.CHARGING and not r.task_id
                        for r in probe.status.robots))

    probe.wait(ready, 'control ready, robot1 online/charging and RMF API matched')
    # Graph discovery at the observer can precede DDS endpoint matching at the coordinator.
    stable_since = time.monotonic()
    while time.monotonic() - stable_since < 2:
        rclpy.spin_once(probe.node, timeout_sec=0.1)
        if not ready():
            raise RuntimeError('Control or RMF API lost readiness during discovery')
    if mode != 'benchmark':
        assert probe.node.count_publishers('/benchmark/events') == 0, 'benchmark_events must default off'
    start = probe.pose
    task = probe.call(request, WorkRequest.Request(
        items=[ItemRequest(item='part_A', count=1)], robot_ids=['robot1'])).task_id

    def moving():
        assert not probe.task_state(task, TaskState.FAILED), 'work failed before cancellation'
        active = [goal for goal, status in probe.goals.items() if status in ACTIVE]
        jobs = [booking for booking, status in probe.bookings.items() if status not in TERMINAL]
        assert len(active) <= 1 and len(jobs) <= 1, (active, jobs)
        if active and jobs and math.dist(start, probe.pose) > 0.25 and probe.reservations().get('stock') == 'robot1':
            return active[0], jobs[0]
        return None

    goal, booking = probe.wait(moving, 'original movement, booking and destination reservation')
    probe.record('cancel_request', task_id=task, goal=goal, booking=booking)
    probe.call(cancel_request, TaskCancel.Request(task_id=task))

    stop_confirmed = False

    def released():
        nonlocal stop_confirmed
        terminal = (probe.goals.get(goal) == GoalStatus.STATUS_CANCELED
                    and probe.bookings.get(booking) == 'canceled')
        if (terminal and not stop_confirmed and not (set(probe.goals.values()) & ACTIVE)
                and probe.pose_sample_at - probe.pose_still_since >= 0.35
                and time.monotonic() - probe.pose_sample_at < 0.4):
            stop_confirmed = True
            probe.record('stop_confirmed', goal=goal, booking=booking, pose=probe.pose)
        if probe.reservations().get('stock') == 'robot1':
            return False
        assert terminal and stop_confirmed, 'destination released before canceled goal, booking and stationary pose'
        return True

    probe.wait(released, 'destination reservation released after canceled MoveTo and RMF booking', 55)
    pending = result_service.call_async(MoveTo.Impl.GetResultService.Request(goal_id=UUID(uuid=list(bytes.fromhex(goal)))))
    probe.wait(pending.done, 'MoveTo get_result', 5)
    result = pending.result()
    assert result.status == GoalStatus.STATUS_CANCELED and not result.result.success, result
    probe.record('action_result', goal=goal, status=result.status, success=result.result.success)
    probe.wait(lambda: probe.task_state(task, TaskState.CANCELED)
               and math.dist(start, probe.pose) < 0.2
               and not (set(probe.goals.values()) & ACTIVE)
               and all(state in TERMINAL for state in probe.bookings.values())
               and probe.reservations() == {'charge_A': 'robot1'}, 'canceled and returned to charge', 60)
    held = probe.pose
    deadline = time.monotonic() + 1
    while time.monotonic() < deadline:
        rclpy.spin_once(probe.node, timeout_sec=0.05)
        assert math.dist(held, probe.pose) < 0.03 and not (set(probe.goals.values()) & ACTIVE)
    probe.record('cancel_complete', task_id=task, goal=goal, booking=booking)
    if benchmark:
        probe.wait(lambda: benchmark.result(task, booking, goal), 'benchmark correlation')
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            rclpy.spin_once(probe.node, timeout_sec=0.05)
            assert benchmark.result(task, booking, goal)
    if dashboard:
        probe.wait(lambda: dashboard.result(booking, probe.pose), 'dashboard booking and pose age')



def main(mode, path):
    out = Path(path)
    processes = []

    def launch(name, *command):
        with (out / f'{name}.log').open('w') as log:
            processes.append(Popen(command, stdout=log, stderr=STDOUT, start_new_session=True))

    rclpy.init()
    probe = Probe(out)
    try:
        if mode == 'smoke':
            smoke(probe)
        else:
            cancel(probe, out, launch, mode)
    finally:
        for process in reversed(processes):
            if process.poll() is None:
                os.killpg(process.pid, signal.SIGINT)
        forced = []
        for process in processes:
            try:
                process.wait(timeout=12)
            except TimeoutExpired:
                forced.append(process.pid)
                os.killpg(process.pid, signal.SIGKILL)
                process.wait()
        if processes:
            probe.record('shutdown', returncodes=[process.returncode for process in processes])
        probe.trace.close()
        probe.node.destroy_node()
        rclpy.try_shutdown()
        assert not forced, f'Child processes required SIGKILL: {forced}'


if __name__ == '__main__':
    main(*sys.argv[1:])
