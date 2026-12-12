"""Load the upstream CPU test doubles from a read-only checkout."""
import os
import runpy
import sys
from pathlib import Path

upstream_tests = Path(os.environ["RECOVERY_QA_COOP"]) / "repair_control" / "test"
sys.path.insert(0, str(upstream_tests))
runpy.run_path(str(upstream_tests / "conftest.py"))
