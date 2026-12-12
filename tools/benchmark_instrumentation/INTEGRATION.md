# C1 integration points

This plan follows `docs/INTEGRATION_PLAN.md` at
`agent/l1-integration@aa9d042e57eb4dbd11ce41a422f6a2f7c737f856`. It records
future call sites only; no controller, adapter, reservation, or FSM source was
changed. Enable the producer only through an explicit
`benchmark_events:=false`-by-default setting.

`task_id` is the stable logical task ID, API `request_id` is distinct, RMF
`booking_id` maps to schema field `backend_task_id`, and `activity_id` and
`goal_uuid` remain separate. Do not invent missing IDs or equate an Action
result with task completion or physical stop confirmation.

## Producer call map

| File and function in C1 | Event call and known arguments | Required context or limitation |
| --- | --- | --- |
| `repair_control/control_node.py` — `ControlNode.on_work_request` | `events.emit("request", task_id=task.id)` after the logical task is created | The service path has no request ID at this point. |
| `repair_control/control_node.py` — `ControlNode.on_summon` | Emit a request event only after the actual logical task ID is available | Do not mint a task ID for instrumentation; record any absent ID as an integration blocker. |
| `repair_control/control_node.py` — `ControlNode.on_task_cancel` | `events.emit("cancel_requested", task_id=task.id, cancel_source="service")` after the cancellation request is accepted locally | This is a request, not a confirmed stop. |
| `repair_control/scenario_fsm.py` — `ScenarioRunner._run` | Emit assignment/start and the authoritative task terminal with the existing `self.task.id` | Use the actual state/status at each transition; terminal deduplication is per instrumentation instance. |
| `repair_control/scenario_fsm.py` — `SummonRunner._run` | Emit only with the task context actually available at the call site | The runner currently lacks a logical task ID; caller plumbing is required before linking this run. |
| `repair_control/rmf_backend.py` — `RmfIo.send` | Emit the API request attempt with the generated `request_id` | The current send path has no logical-task context; pass it explicitly rather than infer it from payload data. |
| `repair_control/rmf_backend.py` — `RmfBackend._drive` | Correlate known `request_id`, logical `task_id`, and returned RMF `booking_id` | This is the intended join point; do not replace logical `task_id` with the booking. |
| `repair_control/reservations.py` — `Reservations.try_acquire`, `lock_zones`, `unlock_zones` | Emit booking/zone reservation transitions only with IDs present at the operation | These APIs do not consistently receive logical task context; no task ID should be fabricated. |
| `repair_rmf/adapter.py` — `navigate`, `on_goal`, `on_result` | Emit navigation/Action events with known `booking_id`, `activity_id`, and MoveTo `goal_uuid` | The adapter request path does not currently receive the control-side `task_id`. |
| `repair_rmf/adapter.py` — `stop_motion`, stale transition in `tick` | Emit cancel/stale observations; emit `stop_confirmed` only after a defined, verified physical-stop condition | The reviewed path has no independent physical-stop confirmation gate. Action terminal or cancel acknowledgement is insufficient. |

At every call site, pass `ros_time_s` only when it is a valid ROS clock sample.
The recorder independently records monotonic and wall time; equal ROS samples
represent a pause, while a backward sample increments `clock_epoch`.

## Cross-process correlation requirement

The correlation registry is in-memory and local to one instrumentation
instance. It cannot join producer events from separate processes. The
control-side backend can correlate logical task, request, and booking IDs;
the adapter separately sees booking, activity, and MoveTo UUID. Before
claiming a complete chain, the integration must explicitly forward the ID
mapping to the adapter or publish/link those events in one process. A
unit-tested registry does not establish cross-process correlation.

## Completion gates and verification boundary

- One run must show the same explicitly supplied logical `task_id` linked to
  API `request_id`, RMF `booking_id`, `activity_id`, and MoveTo `goal_uuid`.
- Each logical request must have at most one authoritative `terminal` event;
  Action terminal, RMF task terminal, and physical stop confirmation remain
  distinct event types.
- Physical stop confirmation requires a measured stop criterion and a
  verified gate. That criterion is not defined by the reviewed adapter.
- No live ROS graph, controller integration, cross-process event flow, or
  physical stop behavior is validated by this standalone module.

## Consumer compatibility

The producer does not write benchmark reports. Feed its event dictionaries or
published JSONL into the existing `tools/l3/benchmark/benchmark.py` path.
That path remains the sole owner of `metrics.json`, `comparison.csv`, and SVG
generation. The Dashboard loader at visualization commit
`85d8dca6189c53c875106143e46f0ac625b749d8` requires `metrics.json` with a
`runs` list whose entries contain dictionary `metadata` and `metrics`; the
compatibility test also checks the existing `robots` and top-level
`comparisons` fields. The Dashboard UI was not launched.
