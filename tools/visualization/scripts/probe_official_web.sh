#!/usr/bin/env bash
# Check the pinned Alpha images without shared network, ports, or Docker builds.
set -euo pipefail
api_image=ghcr.io/open-rmf/rmf-web/api-server@sha256:0b8c2aaca9f24254e6cf7c0d665f62b568bc7f46fd95fb7b822cad1a2b4c31c2
ui_image=ghcr.io/open-rmf/rmf-web/demo-dashboard@sha256:10f403c9c9c79a88482edbc43deb937a98d368f97c14bad8e618e755086efbaa
api=
ui=
cleanup() {
  if [[ -n $api ]]; then docker stop -t 3 "$api" >/dev/null 2>&1 || true; fi
  if [[ -n $ui ]]; then docker stop -t 3 "$ui" >/dev/null 2>&1 || true; fi
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

docker image inspect "$api_image" "$ui_image" --format '{{.Id}}'
api=$(docker run --detach --rm --pull never --network none --name "codex5-web-api-$$" \
  -e ROS_DOMAIN_ID=155 -e ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST \
  -e RMW_IMPLEMENTATION=rmw_cyclonedds_cpp "$api_image")
for attempt in {1..12}; do
  if docker exec "$api" python3 -c '
import json
from urllib.request import urlopen
with urlopen("http://127.0.0.1:8000/openapi.json", timeout=2) as response:
    spec = json.load(response)
print("OpenAPI", spec["info"]["version"])
paths = spec["paths"]
for path in sorted(paths):
    if path == "/user" or path == "/building_map" or path.startswith(("/fleets", "/tasks")):
        print(",".join(paths[path]), path)
assert any(path.startswith("/fleets") for path in paths)
assert any(path.startswith("/tasks") for path in paths)
' 2>/dev/null; then break; fi
  if [[ $attempt == 12 ]]; then echo 'API startup or OpenAPI probe failed' >&2; exit 1; fi
  sleep .5
done

ui=$(docker run --detach --rm --pull never --network none --name "codex5-web-ui-$$" "$ui_image")
# Use a short-lived Python probe in the Dashboard's own network namespace.
docker run --rm --pull never --network "container:$ui" --entrypoint python3 "$api_image" -c '
import time
from urllib.request import urlopen

for _ in range(12):
    for port in (3000, 80, 8080):
        try:
            with urlopen(f"http://127.0.0.1:{port}/", timeout=2) as response:
                body = response.read().lower()
            if b"<html" in body or b"<!doctype" in body:
                print(f"Official Dashboard HTML served on container port {port}")
                raise SystemExit(0)
        except OSError:
            continue
    time.sleep(.5)
raise SystemExit("Dashboard HTML probe failed")
'
