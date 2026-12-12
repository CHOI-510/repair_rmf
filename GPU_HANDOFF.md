# L1 GPU 관측 및 preflight 인계

**실제 주행 BLOCKED.** `charge_A`는 이전 robot1 장면 시작점 계측 기록과 shop 지도 자유 셀의 근거가 있다. `charge_B`는 Robot2 충전 레이아웃 및 Fake에서 쓰인 설정이며, robot1 경로를 판정할 독립 실측 기록이 없다. 실측과 승인된 경로가 준비되기 전까지 observe-only를 유지한다.

## 실행 선행조건

- [기존 노트북 준비 항목](GPU_PREREQUISITES.md)의 same-host Jazzy, Fast DDS loopback, domain 141, LOCALHOST, robot1 전용 runtime을 사용한다. 실행 전 소스 SHA와 현재 센서 스택을 확인하고 별도 증거 디렉터리를 사용한다.
- Source 실행의 `observe`에는 Jazzy underlay의 ROS Python과 센서 메시지가 필요하다. `report`는 ROS 없이 실행된다. `preflight`에는 PyYAML/Pillow, lifecycle 메시지, 빌드한 협동3 `repair_interfaces`가 필요하다. 설치 후에는 `ros2 run repair_rmf l1_observer`로 같은 CLI를 호출할 수 있다.
- 실측은 장면 및 map landmark를 대조해 scene-to-map 변환과 검토 근거를 확보한다. `charge_B`를 포함해 graph의 모든 waypoint를 계측한다. 기존 설정과 Fake 위치는 계측의 출처로 사용할 수 없다.

## 증거 파일 계약

| 필드 | 저장할 정보 |
| --- | --- |
| `frame` | `map` |
| `scene_to_map.xy_yaw` | 장면 평면을 map으로 옮기는 X/Y 평행이동(m)과 회전(rad) |
| `scene_to_map.source`, `scene_to_map.reviewer` | landmark 대응과 변환 검토 기록 참조 및 검토자 |
| `waypoints.<name>.scene_xy` | 해당 waypoint의 장면 실측 X/Y(m) |
| `waypoints.<name>.map_xy_yaw` | 대상 map에서 확인한 X/Y(m) 및 yaw(rad) |
| `waypoints.<name>.source` | waypoint별 측정 기록 참조 |

도구는 제공된 변환으로 장면 XY를 map 좌표에 투영하고, graph XY 및 trinary PGM 자유 셀을 대조한다. 기존 graph 비교 허용치 0.05 m를 사용한다. `source`와 `reviewer`는 사람이 원본 기록을 찾을 수 있게 남긴다. 도구는 원본 기록의 진위, 방향·footprint·costmap 경로 통과 또는 장면/map 자체의 시각 정합을 자동으로 판정하지 않는다.

## 관측 명령

아래 변수는 노트북의 해당 pinned checkout 및 install 경로를 가리킨다. 준비된 관측 세션에서 실행한다.

```bash
source /opt/ros/jazzy/setup.bash
source "$L1_INSTALL/setup.bash"
source "$L1_OBSERVER_REPO/scripts/env_poc.sh"
L1_LOG=$(mktemp -d /tmp/l1-gpu-observe.XXXXXXXX)
python3 "$L1_OBSERVER_REPO/scripts/verify_poc3.py" observe --seconds 30 \
  > "$L1_LOG/observe.jsonl"
python3 "$L1_OBSERVER_REPO/scripts/verify_poc3.py" report --trace "$L1_LOG/observe.jsonl" \
  > "$L1_LOG/observe-summary.json"
```

실측 또는 승인된 graph가 누락된 지금은 차단 결과를 저장한다. 마지막 JSONL 행에 판정과 이유가 들어가며 예상 종료 코드는 1이다.

```bash
python3 "$L1_OBSERVER_REPO/scripts/verify_poc3.py" preflight --seconds 15 \
  --map "$L1_COOP/repair_navigation/maps/shop.yaml" > "$L1_LOG/preflight.jsonl"
```

실측 증거와 이미 승인된 graph가 모두 확보된 후 같은 명령에 `--evidence "$L1_EVIDENCE"`와 `--graph "$L1_GRAPH"`를 추가한다. 결과 0은 waypoint 및 로봇 준비도 게이트 PASS를 의미한다. 다음 사항도 별도 확인한다.

- 7개 기본 Nav2 lifecycle 외에 실제 기동한 lifecycle 노드의 active 상태
- AMCL scan/map 정합, waypoint 방향 및 양방향 route clearance
- Fleet online, 활성 task/goal 부재, 단일 dispatch owner, 예약·인터락 유지
- 지연·유실이나 reset 시 신규 요청 차단, 동일 task/goal 종결과 정지 증거

기존 `scripts/poc3.py preflight`는 이전 진단 정보를 보존하며 BLOCKED를 반환한다. `watch`는 기존대로 관측만 한다. 이 인계에는 graph 생성이나 이동 호출 단계가 없다.
