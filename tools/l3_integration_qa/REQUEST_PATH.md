# Pinned request path

Evidence is pinned to repair_rmf `agent/l3-task-management` at
`b47deed001b469b34f2e2a24847d8cbf34e6b679` and collaboration
`feat-26-rmf-level1` at `5a536899443a129df97344d06e6197abee050447`.

```mermaid
flowchart TD
    Voice["Voice front end<br/>not present in pinned source tree"]
    GUI["Worker GUI"]
    Web["Web UI"]
    CLI["Control CLI"]
    Srv["WorkRequest.srv<br/>items, workplace, robot_ids<br/>no request_id"]
    Node["ControlNode.on_work_request"]
    DB["repair_database SQLite<br/>task row + inventory transaction<br/>no app request key or RMF booking"]
    Tasks["TaskManager.create<br/>new Tnnn task ID"]
    Runner["ScenarioRunner.start"]
    Summon["Summon service<br/>on_summon → SummonRunner"]
    Select{"move_backend"}
    FSM["ReservationBackend<br/>default"]
    RMF["RmfBackend._drive"]
    Wire["RmfIo.send<br/>new random wire request ID<br/>publish /task_api_requests"]
    Core["RMF Task API / Dispatcher"]
    Booking["RMF booking and task state"]
    Ledger["Separate task_client.py --ledger path"]
    ReqLedger["RequestLedger SQLite<br/>claim, wire ID, booking, phase"]

    Voice -. "if it invokes this ROS service" .-> Srv
    GUI --> Srv
    Web --> Srv
    CLI --> Srv
    Srv --> Node --> Tasks
    Tasks --> DB
    Tasks --> Runner --> Select
    Summon --> Select
    Select -->|fsm| FSM
    Select -->|rmf| RMF --> Wire --> Core --> Booking
    Ledger --> ReqLedger --> Core

    Restart["ControlNode restart<br/>abort unfinished local rows"]
    Forget["RmfBackend process-local maps and<br/>Reservations are reconstructed"]
    Restart --> Forget
    Booking -. "no durable task-to-booking reconciliation" .- Forget
```

The voice front end itself is not in the pinned collaboration tree. The GUI,
web, and CLI paths construct the same `WorkRequest` service request without a
stable idempotency key. A voice client using `/work/request` would inherit that
contract; its actual implementation was not available to inspect.

The standalone ledger is reached only by `tools/l3/task_management/task_client.py`
when its `--ledger` option is supplied. The ordinary `ControlNode` callback and
`RmfBackend` do not construct or call `RequestLedger`. The normal RMF movement
path sends one `robot_task_request` per `mover.go()` call; the business task ID
is not included in the generated wire request ID.

On restart, `ControlNode` invokes the operational database's
`abort_unfinished()` and creates a new `RmfBackend` and in-memory reservations.
The startup path does not query RMF for a booking mapped to the aborted local
task. This is not equivalent to the standalone ledger's explicit
`--reconcile` flow.
