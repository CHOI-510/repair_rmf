#!/usr/bin/env bash
set -eo pipefail
repo=$(cd "$(dirname "$0")/../.." && pwd)
cd "$repo"
export PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$repo:${PYTHONPATH:-}"
case "${1:-cpu}" in
  cpu) python3 -m pytest -q -p no:cacheprovider tests/test_tf_pose.py tests/test_fleet_profile.py tools/l1_validation/tests ;;
  unit) python3 -m pytest -q -p no:cacheprovider tests ;;
  poc1) shift; exec scripts/verify_poc1.sh "$@" ;;
  backend) shift; docker image inspect "${3:-repair-rmf:jazzy}" >/dev/null
           exec scripts/verify_control_backend.sh "$@" ;;
  *) exit 2 ;;
esac
