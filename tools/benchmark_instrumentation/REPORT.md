# Implementation report

## Scope

- Added a standard-library event builder, clock tracker, correlation registry,
  terminal deduplication, and optional ROS String JSON publisher.
- Added independent tests for clock reset/pause, delayed and missing IDs,
  per-instance ID isolation, terminal duplicates and late results, no-op
  behavior, and ROS publication using a mocked `std_msgs.msg.String`.
- Added an output compatibility test through the existing benchmark
  `normalize()`, `summarize()`, and `report.generate()` functions.
- Changed both constructors to default disabled, matching the C1
  `benchmark_events:=false` default and preventing accidental publisher
  creation unless explicitly enabled.
- No files outside `tools/benchmark_instrumentation/` were changed. No
  controller, adapter, reservations, or FSM code was modified.

## Validation

Baseline runs, before QA changes, are preserved verbatim in
`test-results/baseline-instrumentation.txt` (10 tests) and
`test-results/baseline-benchmark.txt` (17 tests). Re-run commands and outputs
for the QA changes are preserved in `test-results/qa-instrumentation.txt` and
`test-results/qa-benchmark.txt`.

Run from this directory:

```bash
python3 -B -m unittest discover -s tests -v
```

Run the existing benchmark regression suite from `tools/l3/benchmark/`:

```bash
python3 -B -m unittest discover -s tests -v
```

QA results:

- Instrumentation suite: 13 tests passed.
- Existing benchmark regression suite: 17 tests passed.
- Pylance diagnostics: no diagnostics in `instrumentation.py` or
  `tests/test_instrumentation.py`.
- `git diff --check`: clean.

The mocked ROS publisher test verifies JSON serialization into
`std_msgs.msg.String` without requiring ROS middleware. Disabled-by-default
tests confirm that no publisher is created and neither clock is read while
off. The compatibility test feeds output through the existing benchmark
normalizer, summary reducer, and report generator, then checks the
Dashboard-facing `metrics.json` contract from the pinned visualization loader
at `85d8dca6189c53c875106143e46f0ac625b749d8` (`runs` entries with dictionary
`metadata` and `metrics`, plus existing `robots` and `comparisons` fields).
The Dashboard UI itself was not launched. GPU and Isaac Sim were not used.

## Compatibility boundary

The module emits raw schema-v1 events only. Existing `benchmark.py` remains
responsible for `metrics.json`, `comparison.csv`, and SVG outputs. Tests check
that generated events continue through that existing path and that the
Dashboard-facing `metrics.json` top-level and per-run keys remain unchanged.
The visualization branch is read-only and remains untouched.

The C1 integration plan was found at
`agent/l1-integration@aa9d042e57eb4dbd11ce41a422f6a2f7c737f856`. Its exact
producer sites and known context gaps are documented in `INTEGRATION.md`.
The in-memory correlation registry does not span processes: the current
adapter path has no control-side logical `task_id`, so end-to-end ID linkage
remains unverified until integration forwards that context.
