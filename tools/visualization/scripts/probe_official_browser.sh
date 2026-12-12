#!/usr/bin/env bash
# Browser smoke for the pinned Alpha bundle. Isolated bridge and loopback ports.
set -euo pipefail
alpha=${1:?OpenRMF_Jazzy_Demo checkout path}
api_image=ghcr.io/open-rmf/rmf-web/api-server@sha256:0b8c2aaca9f24254e6cf7c0d665f62b568bc7f46fd95fb7b822cad1a2b4c31c2
ui_image=ghcr.io/open-rmf/rmf-web/demo-dashboard@sha256:10f403c9c9c79a88482edbc43deb937a98d368f97c14bad8e618e755086efbaa
runtime=$(mktemp -d)
project="codex5-web-$$"
network=
api=
ui=
cleanup() {
  if [[ -n $ui ]]; then docker stop -t 2 "$ui" >/dev/null 2>&1 || true; fi
  if [[ -n $api ]]; then docker stop -t 2 "$api" >/dev/null 2>&1 || true; fi
  if [[ -n $network ]]; then docker network rm "$network" >/dev/null 2>&1 || true; fi
  python3 -c 'import shutil,sys; shutil.rmtree(sys.argv[1])' "$runtime"
}
trap cleanup EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

read -r api_port trajectory_port < <(python3 - <<'PY'
import socket
with socket.socket() as api, socket.socket() as trajectory:
    api.bind(("127.0.0.1", 0))
    trajectory.bind(("127.0.0.1", 0))
    print(api.getsockname()[1], trajectory.getsockname()[1])
PY
)
sed "s/'host': '127.0.0.1'/'host': '0.0.0.0'/" "$alpha/config/rmf_web_local.py" > "$runtime/api.py"
chmod a+r "$runtime/api.py"
network=$(docker network create -o com.docker.network.bridge.enable_ip_masquerade=false "$project")
api=$(docker run --detach --rm --pull never --name "$project-api" --network "$network" \
  --publish "127.0.0.1:$api_port:$api_port" \
  --mount "type=bind,src=$runtime/api.py,dst=/tmp/viz_api.py,readonly" \
  -e RMF_API_SERVER_CONFIG=/tmp/viz_api.py -e RMF_WEB_API_PORT="$api_port" \
  -e ROS_DOMAIN_ID=155 -e ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST \
  -e RMW_IMPLEMENTATION=rmw_cyclonedds_cpp "$api_image")
ui=$(docker run --detach --rm --pull never --name "$project-ui" --network "$network" \
  --publish 127.0.0.1::3000 \
  --mount "type=bind,src=$alpha/scripts/rmf_web_dashboard_entrypoint.sh,dst=/tmp/viz_entrypoint.sh,readonly" \
  -e RMF_SERVER_URL="http://127.0.0.1:$api_port" \
  -e TRAJECTORY_SERVER_URL="ws://127.0.0.1:$trajectory_port" \
  --entrypoint /bin/sh "$ui_image" /tmp/viz_entrypoint.sh)
ui_address=$(docker port "$ui" 3000/tcp)
wait_http() {
  for _ in {1..20}; do
    if curl --noproxy '*' -fsS --max-time 1 "$1" >/dev/null 2>&1; then return; fi
    sleep .3
  done
  echo 'Isolated official Web HTTP endpoint unavailable' >&2
  return 1
}
wait_http "http://127.0.0.1:$api_port/openapi.json"
wait_http "http://$ui_address/"
timeout 20 google-chrome --headless --disable-gpu --disable-background-networking \
  --disable-component-update --disable-default-apps --no-first-run \
  --user-data-dir="$runtime/chrome" --virtual-time-budget=6500 --dump-dom \
  "http://$ui_address/" > "$runtime/dom.html" 2> "$runtime/chrome.stderr"
if [[ -n ${VIZ_OFFICIAL_DOM:-} ]]; then cp "$runtime/dom.html" "$VIZ_OFFICIAL_DOM"; fi
python3 - "$runtime/dom.html" <<'PY'
import re
import sys
from pathlib import Path
page = Path(sys.argv[1]).read_text()
if re.search(r'type=["\x27]password|sign in|log in', page, re.IGNORECASE):
    print("Official Dashboard browser login route rendered")
elif all(re.search(r">\s*" + label + r"\s*<", page) for label in ("Robots", "Tasks", "Map")):
    print("Official Dashboard application rendered Map, Robots and Tasks navigation")
else:
    raise SystemExit("Official Dashboard application rendering was not verified")
PY
