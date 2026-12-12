#!/usr/bin/env python3
"""Observe robot1 or summarize a JSONL observation trace."""
import argparse
from collections import Counter
import json
from pathlib import Path
import sys

import preflight


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', nargs='?', default='observe',
                        choices=('observe', 'preflight', 'move', 'cancel', 'report'))
    parser.add_argument('--seconds', type=float, default=15)
    parser.add_argument('--trace', type=Path)
    args = parser.parse_args()
    if args.mode in ('move', 'cancel'):
        parser.error('command mode unavailable: verified Isaac graph and correlated task/action monitoring are pending')
    if args.mode in ('observe', 'preflight'):
        sys.argv = [sys.argv[0], '--seconds', str(args.seconds)]
        if args.mode == 'preflight':
            sys.argv.append('--check-services')
        preflight.main()
        if args.mode == 'preflight':
            print('Preflight incomplete: fleet, task, graph and reservation gates are pending.',
                  file=sys.stderr)
            return 1
        return 0
    if args.trace is None:
        parser.error('report requires --trace')
    counts = Counter()
    transitions = []
    sensor_blockers = Counter()
    with args.trace.open() as stream:
        for line in stream:
            sample = json.loads(line)
            reason = sample['stale_reason'] or 'fresh'
            counts[reason] += 1
            sensor_blockers.update(sample.get('sensor_blockers', []))
            if sample['stale_transition']:
                transitions.append({'wall_monotonic': sample['wall_monotonic'], 'reason': reason})
    if not counts:
        parser.error('trace contains no samples')
    print(json.dumps({'observation_only': True, 'samples_by_reason': counts,
                      'transitions': transitions, 'samples_by_sensor_blocker': sensor_blockers}, indent=2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
