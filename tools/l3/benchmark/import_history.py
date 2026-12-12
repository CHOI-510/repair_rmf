"""Import the PASS lines emitted by tests/control_backend_e2e.py as untimed checks."""
import argparse
import json
import re
from pathlib import Path

LINE = re.compile(r"^PASS (fsm|rmf) (move charge_[AB]|estop|resume):")


def import_console(path, run_prefix, sha):
    events = []
    for number, text in enumerate(path.read_text().splitlines(), 1):
        match = LINE.match(text)
        if match:
            backend, check = match.groups()
            events.append(dict(schema_version=1, run_id=f"{run_prefix}-{backend}", scenario_id="POC6",
                               backend=backend, environment="fake", evidence_type="historical",
                               source_sha=sha, config_id="poc6-console", robot_count=1,
                               timestamp=None, clock_type="unknown", event_type="verification",
                               check=check, status="pass", source_line=number))
    return events


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("console", type=Path)
    parser.add_argument("out", type=Path)
    parser.add_argument("--run-prefix", required=True)
    parser.add_argument("--source-sha", required=True)
    args = parser.parse_args()
    events = import_console(args.console, args.run_prefix, args.source_sha)
    if not events:
        parser.error("no recognized PoC6 PASS lines")
    args.out.write_text("".join(json.dumps(row) + "\n" for row in events))


if __name__ == "__main__":
    main()
