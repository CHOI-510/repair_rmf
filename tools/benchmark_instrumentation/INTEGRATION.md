# Proposed integration points

This document records future call sites only. The protected control files,
adapter, reservation, and FSM sources were not changed. `task_id` is the
stable logical benchmark request; RMF `booking_id` is emitted as
`backend_task_id`. Keep the API `request_id` distinct.

## Producer call map

| File and function | Event call and exact known arguments | Notes |
| --- | --- | --- |
| `rokey10_b2_3rd_project/repair_control/repair_control/control_node.py` — `ControlNode.on_work_request` | After `task = self.tasks.create(...)`: `events.emit("request", task_id=task.id, requested_robot_ids=list(req.robot_ids), requested_items=items, workplace=workplace)` | The service does not provide an API request ID here. Do not synthesize one. |
| `rokey10_b2_3rd_project/repair_control/repair_control/scenario_fsm.py` — `ScenarioRunner._phase` / `_run_robot` | On actual robot assignment: `events.emit("assigned", task_id=self.task.id, robot_id=robot.id)`; before the first movement: `events.emit("start", task_id=self.task.id, robot_id=robot.id)` | Emit one assignment per task/robot pair. A request may have multiple assigned robots. |
| `rokey10_b2_3rd_project/repair_control/repair_control/control_node.py` — `ControlNode.on_task_cancel` | After `task.cancel_event.set()`: `events.emit("cancel_requested", task_id=task.id, cancel_source="service")` | This is a local cancellation request, not RMF acceptance or a stop confirmation. |
| `rokey10_b2_3rd_project/repair_control/repair_control/scenario_fsm.py` — `ScenarioRunner._finish` | At the authoritative local terminal transition: `events.emit("terminal", task_id=self.task.id, status={"SUCCESS": "success", "FAILED": "failure", "CANCELED": "canceled"}[STATE_NAME[state]], failure_reason=step)` | A timeout needs its own explicit source. Suppress duplicate terminal calls in the module. |
| `rokey10_b2_3rd_project/repair_control/repair_control/rmf_backend.py` — `RmfIo.send` | After assigning `msg.request_id` and before publish: `events.emit("request_attempt", task_id=logical_task_id, request_id=msg.request_id, robot_id=robot_id)` | The current `send(payload)` has no logical-task context. A future integration must pass `logical_task_id` and `robot_id` explicitly rather than infer them from the JSON payload. |
| `rokey10_b2_3rd_project/repair_control/repair_control/rmf_backend.py` — `RmfBackend._drive` | After `task_id = reply["state"]["booking"]["id"]`: `events.correlate(request_id=request, task_id=robot.task_id, booking_id=task_id)` followed by `events.emit("request_accepted", request_id=request, task_id=robot.task_id, booking_id=task_id, robot_id=rid)` | This joins the local task, API request, and RMF booking. Emit `assigned` separately at the actual robot assignment point. |
| `rokey10_b2_3rd_project/repair_control/repair_control/rmf_backend.py` — `RmfIo._on_task` | For each observed relay state: `events.emit("backend_task_state", booking_id=data["booking"]["id"], status=data.get("status", ""))` | This is an observation only; do not make a relay state an authoritative local terminal without a defined mapping. |
| `rokey10_b2_3rd_project/repair_control/repair_control/rmf_backend.py` — `RmfIo._on_status` | On Action status observation: `events.emit("action_observation", robot_id=rid, goal_uuid=bytes(status.goal_info.goal_id.uuid).hex(), action_status=status.status)` | Preserve each goal UUID; the current callback only keeps a per-robot active boolean. |
| `repair_rmf/repair_rmf/adapter.py` — `FakeFleet.on_goal` | On accepted goal: `events.emit("action_start", booking_id=motion.task_id, activity_id=str(motion.execution.identifier), goal_uuid=bytes(handle.goal_id.uuid).hex(), robot_id=ROBOT)` | `motion.task_id` is the RMF booking in this process, not the control-side logical task ID. |
| `repair_rmf/repair_rmf/adapter.py` — `FakeFleet.on_result` | On Action terminal: `events.emit("action_terminal", booking_id=motion.task_id, activity_id=str(motion.execution.identifier), goal_uuid=bytes(motion.handle.goal_id.uuid).hex(), robot_id=ROBOT, status=response.status)` | Keep Action terminal separate from RMF task terminal and physical stop confirmation. |
| `repair_rmf/repair_rmf/adapter.py` — `FakeFleet.stop_motion` and `tick` | On stop request: `events.emit("cancel_requested", booking_id=motion.task_id, activity_id=str(motion.execution.identifier), robot_id=ROBOT)`; after a future verified stop gate: `events.emit("stop_confirmed", booking_id=motion.task_id, activity_id=str(motion.execution.identifier), robot_id=ROBOT)` | The reviewed adapter has no independent physical stop-confirmation hook. Do not emit `stop_confirmed` from a cancel acknowledgement or Action terminal alone. |
| `repair_rmf/repair_rmf/tf_pose.py` — `/clock` callback | `events.emit("clock_sample", ros_time_s=msg.clock.sec + msg.clock.nanosec / 1e9, robot_id=robot_id)` | The module records the ROS epoch and both wall clocks. Equal timestamps represent pause, not reset. |
| `rokey10_b2_3rd_project/repair_control/repair_control/reservations.py` — `Reservations.lock_zones` / `unlock_zones` | Inside the successful per-zone transition: `events.emit("zone_lock", zone=z, holder=holder)` / `events.emit("zone_unlock", zone=k, holder=holder)` | These methods do not receive a logical task ID or robot ID. Add explicit context only if the caller can supply it; do not infer either value. |

## Cross-process correlation requirement

The correlation registry is in-memory and local to one instrumentation object.
`RmfBackend._drive` can join a control `task_id`, API `request_id`, and RMF
booking ID. `repair_rmf/adapter.py` independently sees the booking, activity,
and MoveTo UUID, but the reviewed request path does not carry the control
`task_id` into that process. Do not substitute `booking_id` for `task_id`.
Before enabling adapter events, either forward the mapping as an explicit
benchmark correlation event/context or emit the Action observations in the
control process, where `RmfIo` can associate them with the active request.

## Consumer compatibility

The producer does not write benchmark reports. Feed its event dictionaries or
published JSONL into the existing `tools/l3/benchmark/benchmark.py` path.
That path remains the sole owner of `metrics.json`, `comparison.csv`, and SVG
generation. The expected Dashboard input remains
`metrics.json` with `runs[].metadata`, `runs[].metrics`, `runs[].robots`, and
top-level `comparisons`; this change does not add fields to or replace that
output.
