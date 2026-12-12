"""Prepare a scratch copy with legacy PoC domain guards using the QA domain."""
import json
from pathlib import Path
import shutil
import sys

source, destination, evidence = map(Path, sys.argv[1:])
shutil.copytree(source, destination)
changed = []
for area in ('launch', 'tests', 'scripts'):
    for path in sorted((destination / area).glob('*.py')):
        original = path.read_text()
        adapted = original
        env = "os.environ.get('ROS_DOMAIN_ID')"
        for comparison in ('==', '!='):
            old = f"{env} {comparison} '141'"
            adapted = adapted.replace(old, old.replace('141', '156'))
        adapted = adapted.replace(
            f"({env}, os.environ.get('ROS_AUTOMATIC_DISCOVERY_RANGE')) != ('141', 'LOCALHOST')",
            f"({env}, os.environ.get('ROS_AUTOMATIC_DISCOVERY_RANGE')) != ('156', 'LOCALHOST')",
        )
        if original != adapted:
            path.write_text(adapted)
            changed.append(str(path.relative_to(destination)))
dashboard = destination / 'tools/visualization/serve.py'
if dashboard.is_file():
    original = dashboard.read_text()
    adapted = original.replace('os.environ["ROS_DOMAIN_ID"] = "155"',
                               'os.environ["ROS_DOMAIN_ID"] = "156"')
    if adapted != original:
        dashboard.write_text(adapted)
        changed.append(str(dashboard.relative_to(destination)))
evidence.write_text(json.dumps(changed, indent=2) + '\n')
