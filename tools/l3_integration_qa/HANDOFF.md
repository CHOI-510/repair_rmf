# L3 integration QA handoff

## Branch and scope

- Branch: `agent/l3-integration-qa`
- Base: repair_rmf `agent/l3-task-management` at
  `b47deed001b469b34f2e2a24847d8cbf34e6b679`
- Read-only collaboration source: `feat-26-rmf-level1` at
  `5a536899443a129df97344d06e6197abee050447`
- All test code, diagram, report, and logs are under
  `tools/l3_integration_qa/`. No production file was changed.

## Reproduce

Use the detached collaboration worktree at the pinned SHA:

```bash
bash tools/l3_integration_qa/run_qa.sh /path/to/rokey10_b2_3rd_project-at-5a536899
```

The script checks the collaboration SHA before running:

- SQLite ledger crash/restart and independent-process claim tests.
- The existing Codex 3 SQLite ledger unit suite.
- The actual pinned `ControlNode.on_work_request` and `ScenarioRunner` with
  an actual `RmfBackend` and a CPU fake transport.
- Existing L1 backend, database, and retry/recovery Fake tests.

The raw-path test uses ROS import stubs only. It does not claim to publish a
real ROS message or start RMF Core.

## Results

- QA crash/restart suite: 4 passed.
- QA raw-control-path suite: 2 passed; the replay test confirms a completed
  identical work request is accepted as a new task and generates new
  RMF-shaped submissions.
- Existing Codex 3 ledger unit tests: 3 passed.
- Existing selected L1 Fake tests: 27 passed.
- Full RMF Core/Fake crash suite: blocked in this environment (Docker API
  permission denied; `rmf_adapter` and installed RMF schemas are unavailable).
- No physical robot, Isaac Sim, GPU, or production sources were used.

Full findings and PASS/PARTIAL/FAIL/BLOCKED distinctions are in
[`REPORT.md`](./REPORT.md). The path diagram is in
[`REQUEST_PATH.md`](./REQUEST_PATH.md). Logs are in `test-results/`.

## Handoff conclusion

The independent request ledger provides an at-most-one claim for the same
stable key, but it is not wired into the collaboration request path. The
operational service contract has no idempotency key, raw RMF publication uses
a new wire UUID, and controller startup does not recover the local task's RMF
booking. Do not treat the standalone ledger's PASS as an L3 integration PASS.

Before calling the operational path safe, integrate a caller-generated stable
operation key with the control database and RMF booking mapping, then validate
actual process crashes and reconciliation in an isolated CPU/Fake RMF
environment. Preserve the existing same-process stop/reservation checks, and
persist their ownership state across controller restart.
