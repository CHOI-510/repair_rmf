import importlib
import os
from pathlib import Path
import runpy
import subprocess
import sys
import tempfile
import time
import types
import unittest
import uuid
from types import SimpleNamespace
from unittest.mock import patch

COLLAB_SHA = "5a536899443a129df97344d06e6197abee050447"
COLLAB_ROOT_VALUE = os.environ.get("COLLAB_REPO_ROOT")
COLLAB_ROOT = Path(COLLAB_ROOT_VALUE) if COLLAB_ROOT_VALUE else None
if COLLAB_ROOT is None or not COLLAB_ROOT.is_dir():
    raise unittest.SkipTest("set COLLAB_REPO_ROOT to the detached L1 source worktree")


def _install_ros_import_stubs():
    def module(name, attributes):
        value = sys.modules.get(name)
        if value is None:
            value = types.ModuleType(name)
            sys.modules[name] = value
        value.__dict__.update(attributes)
        if "." in name:
            parent_name, child = name.rsplit(".", 1)
            parent = sys.modules.get(parent_name)
            if parent is None:
                parent = types.ModuleType(parent_name)
                sys.modules[parent_name] = parent
            setattr(parent, child, value)

    module("rclpy.callback_groups", {
        "ReentrantCallbackGroup": type("ReentrantCallbackGroup", (), {}),
    })
    module("rclpy.executors", {
        "MultiThreadedExecutor": type("MultiThreadedExecutor", (), {}),
    })
    module("rclpy.node", {"Node": type("Node", (), {})})
    module("std_srvs.srv", {"SetBool": type("SetBool", (), {})})
    module("geometry_msgs.msg", {
        "PoseWithCovarianceStamped": type("PoseWithCovarianceStamped", (), {}),
    })


def _load_collaboration_code():
    actual_sha = subprocess.check_output(
        ["git", "-C", str(COLLAB_ROOT), "rev-parse", "HEAD"],
        text=True,
    ).strip()
    if actual_sha != COLLAB_SHA:
        raise RuntimeError(f"expected pinned L1 SHA {COLLAB_SHA}, got {actual_sha}")

    sys.path.insert(0, str(COLLAB_ROOT / "repair_control" / "test"))
    runpy.run_path(str(COLLAB_ROOT / "repair_control" / "test" / "conftest.py"))
    _install_ros_import_stubs()
    return (
        importlib.import_module("repair_control.control_node"),
        importlib.import_module("repair_control.rmf_backend"),
        importlib.import_module("repair_common.config_loader"),
        importlib.import_module("repair_database.db"),
        importlib.import_module("fakes"),
        importlib.import_module("repair_interfaces.msg"),
    )


class FakeRmfIo:
    def __init__(self, node, location_xyyaw):
        self.node = node
        self.location_xyyaw = location_xyyaw
        self.sent = []
        self.destinations = {}
        self.poses = {
            rid: location_xyyaw(node.locs, robot.home)[:2]
            for rid, robot in node.robots.items()
        }

    def ready(self):
        return True

    def send(self, payload):
        wire_id = f"wire-{uuid.uuid4()}"
        if payload["type"] == "robot_task_request":
            robot_id = payload["robot"]
            task_id = self.node.robots[robot_id].task_id
            waypoint = payload["request"]["description"]["phases"][0]["activity"][
                "description"
            ]["one_of"][0]["waypoint"]
            booking_id = f"booking-{wire_id}"
            self.destinations[booking_id] = (
                robot_id,
                self.location_xyyaw(self.node.locs, waypoint)[:2],
            )
            self.sent.append({
                "logical_task_id": task_id,
                "wire_request_id": wire_id,
                "payload": payload,
            })
        return wire_id

    def response(self, request_id):
        return {
            "success": True,
            "state": {"booking": {"id": f"booking-{request_id}"}},
        }

    def status(self, booking_id):
        robot_id, destination = self.destinations[booking_id]
        self.poses[robot_id] = destination
        return "completed"

    def action_active(self, _robot_id):
        return False

    def pose(self, robot_id):
        return self.poses[robot_id]

    def moving(self, _robot_id):
        return False

    def cancel_motion(self, _robot_id):
        pass


class RawControlPathTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        (
            cls.control_node,
            cls.rmf_backend,
            cls.config_loader,
            cls.db_module,
            cls.fakes,
            cls.interface_messages,
        ) = _load_collaboration_code()

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        database = self.db_module.RepairDB(
            str(Path(self.temp.name) / "repair.sqlite")
        )
        self.node = self.fakes.FakeNode(db=database, move_time=0.001)
        self.node.equipment = SimpleNamespace(bay_vehicle=lambda _workplace: True)
        self.node._validate = lambda items, workplace: (
            self.control_node.ControlNode._validate(self.node, items, workplace)
        )
        self.io = FakeRmfIo(
            self.node,
            self.config_loader.location_xyyaw,
        )
        self.node.mover = self.rmf_backend.RmfBackend(self.node, io=self.io)

    def _request(self):
        return SimpleNamespace(
            items=[SimpleNamespace(item="part_A", count=1)],
            workplace=self.node.tasks.default_workplace,
            robot_ids=[],
        )

    def _submit(self):
        response = SimpleNamespace(accepted=False, task_id="", message="")
        self.control_node.ControlNode.on_work_request(
            self.node, self._request(), response
        )
        return response

    def _wait_for(self, condition, message):
        deadline = time.monotonic() + 8
        while time.monotonic() < deadline:
            if condition():
                return
            time.sleep(0.01)
        self.fail(message)

    def test_work_request_contract_has_no_idempotency_key(self):
        service = (COLLAB_ROOT / "repair_interfaces/srv/WorkRequest.srv").read_text()
        backend = (COLLAB_ROOT / "repair_control/repair_control/rmf_backend.py").read_text()
        control = (COLLAB_ROOT / "repair_control/repair_control/control_node.py").read_text()

        self.assertNotIn("request_id", service)
        self.assertNotIn("RequestLedger", control)
        self.assertNotIn("RequestLedger", backend)
        self.assertIn("msg.request_id = f'repair-control-{uuid.uuid4()}'", backend)
        self.assertIn("self._pub.publish(msg)", backend)

    def test_same_work_request_replays_as_new_rmf_tasks_after_completion(self):
        with patch.object(self.rmf_backend, "POLL", 0.002), patch.object(
            self.rmf_backend, "STILL_SEC", 0.01
        ):
            first = self._submit()
            self.assertTrue(first.accepted, first.message)
            first_task = self.node.tasks.get(first.task_id)
            self._wait_for(
                lambda: first_task.state == self.interface_messages.TaskState.ASSISTING,
                "first work request did not reach worker-assisting state",
            )
            first_send_count = len(self.io.sent)
            self.assertGreater(first_send_count, 0)

            active_replay = self._submit()
            self.assertFalse(active_replay.accepted)
            self.assertEqual(len(self.io.sent), first_send_count)

            first_task.done_event.set()
            self._wait_for(first_task.finished, "first work request did not finish")

            replay = self._submit()
            self.assertTrue(replay.accepted, replay.message)
            self.assertNotEqual(first.task_id, replay.task_id)
            second_task = self.node.tasks.get(replay.task_id)
            self._wait_for(
                lambda: second_task.state == self.interface_messages.TaskState.ASSISTING,
                "replayed work request did not start",
            )
            second_sends = [
                event for event in self.io.sent
                if event["logical_task_id"] == replay.task_id
            ]
            self.assertTrue(second_sends)
            self.assertGreater(len(self.io.sent), first_send_count)
            self.assertEqual(
                len({event["wire_request_id"] for event in self.io.sent}),
                len(self.io.sent),
            )

            second_task.done_event.set()
            self._wait_for(second_task.finished, "replayed work request did not finish")


if __name__ == "__main__":
    unittest.main()
