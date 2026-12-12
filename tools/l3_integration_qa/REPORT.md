# Open-RMF L3 request-path and crash-recovery QA

## Result summary

The Codex 3 SQLite request ledger works as an independent submission guard in
its own client path. It is **not connected to the current collaboration
control path**. The pinned control path accepts repeated work through
`/work/request`, creates a new local task, and reaches a raw RMF publisher
without consulting that ledger.

| Area | Independent Codex 3 tool | Current collaboration path |
| --- | --- | --- |
| Repeated stable request ID | **PASS** for SQLite register/claim: wire ID is retained and a second claim is refused. Full RMF Core behavior was not rerun here. | **FAIL / unsupported**: `WorkRequest.srv` has no request ID; no stable key reaches the controller. |
| Same work content with distinct request IDs | **FAIL** as semantic dedup: each distinct key is independently claimable. This can be correct only if the caller gives each intentional operation a distinct identity and reuses it on retries. | **FAIL** after completion: the same service body creates a new `Tnnn` task and causes new RMF-shaped movement submissions. |
| Concurrent same-key submissions | **PASS** in independent multi-process SQLite claim test: exactly one process claims. | **PARTIAL**: same-workplace active work is rejected by an in-memory guard, not coalesced or replayed from a durable idempotency record. A sequential replay is accepted. |
| Request in progress replay | **PASS at ledger claim layer**: no second claim. Prior report also records a Fake Core replay result, but it was not rerun for this QA. | **PARTIAL**: active same-workplace duplicates are rejected; there is no request-to-existing-task response mapping. |
| Crash/restart state | **PASS at SQLite layer** for the phases in the test matrix below; unknown submission outcome remains non-retryable by default. | **FAIL** for business-task recovery: startup marks unfinished local work canceled and does not reconcile it with a persisted RMF booking. |
| Actual raw-path bypass | N/A | **FAIL, confirmed**: the tested `ControlNode` callback reaches `RmfBackend` without the ledger. |

This report distinguishes a successful test of the standalone ledger from a
safe operational integration. A passing test that detects a bypass means the
test ran successfully; it does not mean the production path passed.

## Pinned code and method

- repair_rmf `agent/l3-task-management`:
  `b47deed001b469b34f2e2a24847d8cbf34e6b679`
- collaboration `feat-26-rmf-level1`, latest remote SHA fetched for this QA:
  `5a536899443a129df97344d06e6197abee050447`
- collaboration `main` at pin time: `fccb66f82fe22cb274e1090c9aa8b24578e13b31`
- repair_rmf `main` at pin time: `564c44079486e7fce3ea0822ba70bdafc59d9628`

The previous Codex 3 report was written against collaboration
`aadd520012ce6c6515374e33e7d54c4603d1cc24`, not the latest L1 SHA above.
Its `REPORT.md` documents a CPU/Fake recovery run and reports a 32-subrun
PASS. The independent report and `HANDOFF.md` also state that integration with
the operational controller/database is a future step. Those RMF Core results
were not independently rerun in this task.

Production source was only read. All new code and logs are under
`tools/l3_integration_qa/`.

## Actual request path and bypass evidence

1. The GUI, web UI, and control CLI call the same `WorkRequest` service. The
   service fields are only `items`, `workplace`, and `robot_ids`; there is no
   idempotency/request identifier. No voice-recognition producer was present
   in the pinned source tree. If one submits to `/work/request`, it inherits
   this service contract.
2. `ControlNode.on_work_request` serializes admission with `self.lock`, checks
   whether the workplace is already active, creates a new `TaskManager` task,
   atomically records that task with inventory deduction, sets robot task IDs,
   then starts `ScenarioRunner`. The transaction protects local task and stock
   consistency; it does not record an incoming request key or RMF booking.
3. `ScenarioRunner` calls `node.mover.go()`. `move_backend` defaults to `fsm`;
   with `move_backend:=rmf`, `RmfBackend._drive` sends a `robot_task_request`
   for each movement.
4. `RmfIo.send` generates a fresh `repair-control-<uuid>` and publishes
   directly to `/task_api_requests`. Neither `ControlNode` nor `RmfBackend`
   imports or calls `RequestLedger`.
5. The ledger is reached only by the separate
   `tools/l3/task_management/task_client.py --ledger ...` command. The raw
   client path remains available without `--ledger`.

Source references pinned to their commit:

- [WorkRequest.srv](https://github.com/CHOI-510/rokey10_b2_3rd_project/blob/5a536899443a129df97344d06e6197abee050447/repair_interfaces/srv/WorkRequest.srv)
- [ControlNode.on_work_request](https://github.com/CHOI-510/rokey10_b2_3rd_project/blob/5a536899443a129df97344d06e6197abee050447/repair_control/repair_control/control_node.py#L118-L139)
- [ControlNode startup and backend selection](https://github.com/CHOI-510/rokey10_b2_3rd_project/blob/5a536899443a129df97344d06e6197abee050447/repair_control/repair_control/control_node.py#L62-L98)
- [RmfIo.send and RmfBackend._drive](https://github.com/CHOI-510/rokey10_b2_3rd_project/blob/5a536899443a129df97344d06e6197abee050447/repair_control/repair_control/rmf_backend.py#L86-L91)
- [RepairDB task schema and restart handling](https://github.com/CHOI-510/rokey10_b2_3rd_project/blob/5a536899443a129df97344d06e6197abee050447/repair_database/repair_database/db.py#L37-L55)
- [RequestLedger](https://github.com/CHOI-510/repair_rmf/blob/b47deed001b469b34f2e2a24847d8cbf34e6b679/tools/l3/task_management/request_ledger.py)
- [task_client ledger gate and raw fallback](https://github.com/CHOI-510/repair_rmf/blob/b47deed001b469b34f2e2a24847d8cbf34e6b679/tools/l3/task_management/task_client.py#L247-L352)

The fake-transport regression invokes the pinned `ControlNode.on_work_request`
and actual `ScenarioRunner`/`RmfBackend`, while replacing the ROS RMF transport
with a deterministic CPU fake. It observed:

- A repeated request while the first task was active was rejected by the
  same-workplace guard and emitted no additional fake RMF request.
- After the first task completed, the identical `WorkRequest` was accepted as
  a different local task ID and emitted additional fake RMF requests with new
  wire IDs.

This reproduces the application-level retry gap without claiming that DDS or
RMF Core was running. The direct publisher implementation is separately
verified by source inspection.

## Duplicate-request findings

| Case | Observation | Verdict |
| --- | --- | --- |
| Same ledger request ID, same payload/scope | The row and wire ID remain stable; only one claim succeeds, including across independent processes. | **PASS — standalone ledger only** |
| Same ledger request ID, changed payload or scope | Existing ledger unit tests reject the conflict. | **PASS — standalone ledger only** |
| Same payload, different ledger request IDs | Both rows can be registered and claimed. The ledger does not infer a duplicate from payload equality. | **FAIL for semantic dedup requirement** |
| Same `WorkRequest` while same workplace is active | Current controller rejects the second call as “workplace active”; it does not return the original task ID/result. | **PARTIAL** |
| Same `WorkRequest` after the first task finishes | The callback creates a new task and the fake RMF transport observes new RMF-shaped submissions. | **FAIL** |
| Same raw RMF API request ID resubmitted to Core | Codex 3's earlier report records a Core duplicate-start failure for the raw path. This task did not rerun Core. | **PARTIAL — documented prior FAIL, not rerun** |

Payload hashing alone should not suppress every identical work body: a second
intentional request can legitimately repeat the same items. The caller must
generate an operation/idempotency key once per user intent and reuse that key
for transport retries. If independently recognized duplicate voice events
receive new keys, a separate explicit deduplication policy is needed; it must
not silently collapse legitimate later work.

## Crash windows

The process-crash tests use `os._exit` against the real standalone SQLite
ledger and reopen the same file. They do not publish to RMF. In particular,
the `after_publish_before_reply` case verifies only that the ledger state is
the same `submitting` state; it does not pretend a task was actually
published.

| Required window | Standalone ledger evidence | Operational control path |
| --- | --- | --- |
| 1. Request received, before ledger registration | Process exit leaves no ledger row; a later same-key registration is possible. | **BLOCKED**: `WorkRequest` supplies no stable key, so retry identity cannot be recovered. |
| 2. SQLite row written | Process exit preserves phase `new`; one later claim succeeds. | **PARTIAL**: local task + inventory are transactional, but the row has no application idempotency key or RMF mapping. |
| 3. Claim written, immediately before RMF publish | Process exit leaves `submitting`; a second claim is refused. | **FAIL**: the operational publisher has no durable claim. |
| 4. RMF publish, before response | Ledger remains `submitting`, indistinguishable from window 3; safe retry is blocked pending reconciliation. RMF publish itself was not run. | **FAIL / BLOCKED**: raw send path has no ledger; Core behavior not re-exercised here. |
| 5. RMF response received, before booking save | The durable row is still `submitting`; a prevalidated state-relay match is required. This external reconciliation path was not run here. | **FAIL**: the operational DB has no booking field or request-to-booking join. |
| 6. Booking ID saved | Process exit preserves phase `accepted` and booking ID; another claim is refused. | **FAIL**: no equivalent operational mapping exists. |
| 7. Task in progress | SQLite keeps phase `executing` and the saved state. This proves storage, not continuous monitoring or Core recovery. | **FAIL**: startup does not rebuild or reconcile the in-flight task. |
| 8. Task completed before terminal result save | If only `underway` was persisted, restart still sees `executing` and does not resubmit. An authoritative state lookup is required to learn completion. | **FAIL / BLOCKED**: no application-to-booking mapping exists to perform that lookup. |
| Terminal result saved, then process exits | Terminal status survives restart and claim remains blocked. | **FAIL for dedup/recovery**: local completed rows exist, but a repeated service request has no key to find them. |

The task client exposes crash hooks for registration, post-publish, booking
acknowledgement, and terminal observation. It has no separate hook between
`claim()` and `publish()`. The SQLite process tests cover that durable state
directly. The previous report's full Fake Core crash matrix was not rerun
because this environment has no Docker daemon access or installed RMF adapter.

## Safety verdicts

| Safety requirement | Standalone ledger | Current L1 implementation |
| --- | --- | --- |
| Do not resend an uncertain request | **PASS at claim layer**: `submitting`/`uncertain` cannot claim again; reconciliation is explicit. | **FAIL**: the ordinary control request path has no durable claim. Same-process lost-response handling quarantines movement, but that map is not persistent. |
| Confirm existing booking before creating another task | **PARTIAL**: `--reconcile` requires one correlated status candidate; no candidate or multiple candidates stays uncertain. Full Core lookup not rerun. | **FAIL**: no request-to-booking key is available to the controller. |
| Keep reservation until physical stop is certain | **N/A** to the standalone ledger. | **PARTIAL**: 27 selected Fake unit tests pass for same-process stop/reservation gating. `Reservations.owner/transit` and `RmfBackend._unconfirmed` are in memory; restart behavior is not recovered or tested. |
| Separate FSM/RMF movement ownership | **N/A** to the standalone ledger. | **PARTIAL**: one configured `node.mover` is selected at startup (default `fsm`), and the current scenario uses it. No durable owner generation or restart reconciliation prevents an old RMF booking from outliving the restarted controller's local state. |

`RepairDB.abort_unfinished()` marks unfinished local rows `CANCELED` and closes
open waits at controller startup. It does not cancel or query RMF. `ControlNode`
creates a new `TaskManager`, `Reservations`, and `RmfBackend`; the latter's
`_unconfirmed` and RMF state caches are process-local. Startup recovery is
therefore not equivalent to restoring the RMF task.

## Test evidence and environment

The reproducible CPU-only run is:

```bash
bash tools/l3_integration_qa/run_qa.sh /path/to/rokey10_b2_3rd_project-at-5a536899
```

Results from the final run:

- QA SQLite crash/restart/concurrency tests: **4 passed**.
- QA raw controller path tests: **2 passed** (including replay reproduction).
- Existing Codex 3 `test_request_ledger.py`: **3 passed**.
- Existing L1 RMF backend, DB integration/stability, and retry/recovery Fake
  tests at the pinned L1 SHA: **27 passed**.
- Total across these separate suites: **36 passed**.
- Logs: [QA crash/recovery](./test-results/qa-crash-recovery.txt),
  [raw control path](./test-results/qa-raw-control-path.txt),
  [standalone ledger tests](./test-results/l3-ledger-unit-tests.txt),
  [L1 Fake tests](./test-results/l1-fake-unit-tests.txt).

Not run / not verified:

- Full `verify_recovery.py` against RMF Core and Fake fleet: **BLOCKED**.
  Docker API access is denied; the host also lacks `rmf_adapter` and the
  installed RMF API schema directory required by the client tests.
- Voice-recognition producer-to-service call chain: **BLOCKED**; no voice
  producer is present in the pinned source tree.
- Actual DDS publication, Dispatcher/Core recovery, RMF process restart,
  physical robot stop, Isaac Sim, and real equipment interlocks: **NOT TESTED**.

No robot, Isaac Sim, GPU, Docker container, or production source edit was used.

## Required integration before operational PASS

1. Add a stable idempotency/operation key to `WorkRequest.srv` and propagate it
   from GUI, web, CLI, and any voice producer. A transport retry must reuse the
   same key. Define behavior for a same-content, new-user-intent request.
2. Integrate the durable key, task row, inventory mutation, reservation intent,
   wire request ID, RMF booking ID, and terminal result in the operational
   database/outbox transaction. Do not rely on a separate CLI SQLite file.
3. Make every RMF submission pass through the same claim boundary. Ensure
   ambiguous submissions remain blocked until a unique authoritative booking
   match is found; otherwise require operator reconciliation.
4. Persist backend/ownership generation and in-flight reservations. On restart,
   reconcile RMF booking and MoveTo/physical stop before clearing reservations,
   assigning another backend, or returning a terminal result.
5. Add real process-kill tests around the actual control callback and RMF
   publisher, including Core/relay restart. Keep CPU/Fake and isolated from
   production ROS domains.
