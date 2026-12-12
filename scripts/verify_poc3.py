#!/usr/bin/env python3
"""Run the L1 observer from a source checkout with the ROS underlay sourced."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from repair_rmf.l1_observer import main  # noqa: E402

if __name__ == '__main__':
    sys.exit(main())
