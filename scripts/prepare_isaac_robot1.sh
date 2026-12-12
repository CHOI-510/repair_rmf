#!/usr/bin/env bash
# 협동3의 지정 ref 를 git 밖 런타임 디렉터리로 내보내 robot1 단독(장비 비활성) 장면을 만든다.
# 원본 체크아웃은 읽기만 한다. 사용: prepare_isaac_robot1.sh <협동3 repo> <ref> <새 디렉터리>
set -euo pipefail
repo=$1; ref=$2; out=$3
here="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
[ ! -e "$out" ] || { echo "이미 있음: $out" >&2; exit 1; }
mkdir -p "$out"
git -C "$repo" archive "$ref" | tar -x -C "$out"
git -C "$repo" rev-parse "$ref" > "$out/SOURCE_SHA"
cp "$here/config/fastdds_loopback.xml" "$out/fastdds_whitelist.xml"   # run_isaac.sh 가 이 파일을 지정한다
python3 - "$out/isaacpjt/repair_shop/sim_config.yaml" <<'PY'
import sys, yaml
p = sys.argv[1]
c = yaml.safe_load(open(p, encoding='utf-8'))
c['robots'] = [r for r in c['robots'] if r['name'] == 'robot1']
c['spawn_from_config'] = False
c.pop('equipment', None)
yaml.safe_dump(c, open(p, 'w', encoding='utf-8'), allow_unicode=True, sort_keys=False)
PY
echo "$out ($(cat "$out/SOURCE_SHA"))"
