# Benchmark instrumentation handoff

- Worktree branch: `agent/benchmark-instrumentation-qa`
- Base commit: `25b8b903b7cf41eadb9cc40016f795da8248627b`
- Scope: `tools/benchmark_instrumentation/` only
- Schema source: `tools/l3/benchmark/DATA_SCHEMA.md` at the base commit
- The C1 plan is pinned at
  `agent/l1-integration@aa9d042e57eb4dbd11ce41a422f6a2f7c737f856`; see
  `INTEGRATION.md` for the mapped producer sites and missing-context blockers.

Run the focused module tests from this directory:

```bash
python3 -B -m unittest discover -s tests -v
```

Run the existing benchmark suite separately:

```bash
cd ../l3/benchmark
python3 -B -m unittest discover -s tests -v
```

Baseline results (10 module tests and 17 benchmark tests) are preserved in
`test-results/baseline-*.txt`. QA results (13 module tests and 17 benchmark
tests) are preserved in `test-results/qa-*.txt`.

The generated benchmark report retains the Dashboard loader's expected
`runs[].metadata` and `runs[].metrics` shape. The Dashboard UI was not launched.

The producer defaults to disabled; the ROS integration parameter must default
to `benchmark_events:=false`. Do not enable it in the controller until shared
run metadata and logical-task/request/booking correlation are supplied.
Cross-process correlation cannot be inferred by this in-memory module; the
control node must forward the IDs to any separate adapter producer.

This work does not enable movement, alter protected control behavior, or
validate live ROS delivery or physical stop confirmation. GPU and Isaac Sim
were not used.
