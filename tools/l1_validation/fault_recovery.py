#!/usr/bin/env python3
"""Run the stock PoC 1 ROS/RMF harness with an extra failure-recovery request."""
import argparse
import importlib.util
import os
from pathlib import Path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--evidence', required=True, type=Path)
    args = parser.parse_args()
    if (os.environ.get('L1_FAKE_ISOLATED'), os.environ.get('ROS_DOMAIN_ID'),
            os.environ.get('ROS_AUTOMATIC_DISCOVERY_RANGE')) != ('1', '151', 'LOCALHOST'):
        parser.error('requires the isolated Fake container runner')
    path = Path(__file__).resolve().parents[2] / 'tests/poc1_e2e.py'
    spec = importlib.util.spec_from_file_location('poc1_e2e', path)
    harness = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(harness)

    class RecoveryProbe(harness.Probe):
        def scenario(self, case, log_path):
            super().scenario(case, log_path)
            self.set_fake('fail_rate', 0.0)
            old_tasks = set(self.tasks)
            next_task = self.submit('charge_A')
            assert next_task not in old_tasks
            state = self.wait(lambda: self.terminal(next_task), 'recovery terminal', timeout=35)
            assert state['status'] == 'completed', state
            self.wait(lambda: self.pose and abs(self.pose[0] + 15.5) < .12
                      and abs(self.pose[1] + 7.7) < .12, 'recovery pose')
            import re
            goals = re.findall(r'GOAL_ACCEPTED task=(\S+) uuid=([0-9a-f]+)', log_path.read_text())
            assert len(goals) == 2 and goals[1][0] == next_task
            assert goals[0][0] != goals[1][0] and goals[0][1] != goals[1][1]
            print('PASS failed MoveTo followed by completed request with distinct task and goal UUID')

    args.evidence.mkdir(parents=True, exist_ok=True)
    harness.launch_case('stale', args.evidence)
    harness.Probe = RecoveryProbe
    harness.launch_case('failure', args.evidence)


if __name__ == '__main__':
    main()
