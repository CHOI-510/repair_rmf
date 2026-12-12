#!/usr/bin/env bash
set -euo pipefail

tool_dir=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
repo_root=$(git -C "$tool_dir" rev-parse --show-toplevel)
collab_root=${1:-${COLLAB_REPO_ROOT:-}}
if [[ -z "$collab_root" ]]; then
    echo "usage: bash $0 /path/to/pinned/rokey10_b2_3rd_project-worktree" >&2
    exit 2
fi

expected_sha=5a536899443a129df97344d06e6197abee050447
actual_sha=$(git -C "$collab_root" rev-parse HEAD)
if [[ "$actual_sha" != "$expected_sha" ]]; then
    echo "expected collaboration SHA $expected_sha, got $actual_sha" >&2
    exit 2
fi

out_dir="$tool_dir/test-results"
mkdir -p "$out_dir"
export COLLAB_REPO_ROOT="$collab_root"

(
    cd "$repo_root"
    python3 -B -m unittest discover -s "$tool_dir" -p test_crash_recovery.py -v
) 2>&1 | tee "$out_dir/qa-crash-recovery.txt"

(
    cd "$repo_root/tools/l3/task_management"
    python3 -B -m unittest -v test_request_ledger
) 2>&1 | tee "$out_dir/l3-ledger-unit-tests.txt"

(
    cd "$repo_root"
    python3 -B -m unittest discover -s "$tool_dir" -p test_raw_control_path.py -v
) 2>&1 | tee "$out_dir/qa-raw-control-path.txt"

(
    cd "$collab_root/repair_control"
    PYTHONDONTWRITEBYTECODE=1 python3 -m pytest -p no:cacheprovider -q \
        test/test_rmf_backend.py \
        test/test_db_integration.py \
        test/test_db_stability.py \
        test/test_recovery.py
) 2>&1 | tee "$out_dir/l1-fake-unit-tests.txt"
