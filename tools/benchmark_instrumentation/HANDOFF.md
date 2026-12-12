# Benchmark instrumentation handoff

- Worktree branch: `agent/benchmark-instrumentation`
- Base commit: `6a7b3f1b33f071095fcd8191acc51cef6310bd30`
- Scope: `tools/benchmark_instrumentation/` only
- Schema source: `tools/l3/benchmark/DATA_SCHEMA.md` at the base commit
- The public reference trees did not contain `INTEGRATION_PLAN.md`; see
  `INTEGRATION.md` for the precise proposed producer calls and the remaining
  cross-process correlation requirement.

Run the focused module tests from this directory:

```bash
python3 -B -m unittest discover -s tests -v
```

Run the existing benchmark suite separately:

```bash
cd ../l3/benchmark
python3 -B -m unittest discover -s tests -v
```

At handoff, the instrumentation suite has 10 passing tests and the existing
benchmark suite has 17 passing tests. The generated benchmark report retains
the Dashboard loader's expected `runs[].metadata` and `runs[].metrics` shape.

The producer is opt-in. Do not enable it in the controller until shared run
metadata and the logical-task/request/booking correlation are supplied.
Cross-process correlation cannot be inferred by this in-memory module; the
control node must forward those IDs to any separate adapter producer.

This work does not enable movement, alter control behavior, or validate live
ROS delivery. GPU and Isaac Sim were not used.
