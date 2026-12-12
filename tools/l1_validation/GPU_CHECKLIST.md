# PoC 3 공용 GPU 체크리스트

3차 CPU/Fake 기준은 repair_rmf `564c440`, 검증 브랜치 시작점 `f92cda7`,
협동3 `aadd520`이다. 실행할 본체 SHA는 Claude 안정화 커밋 수령 후 별도로 기록한다.

1. **준비**. 두 저장소를 독립 경로에 두고 각 SHA와 Nav2 설정, fleet/graph 파일을 기록한다.
   Isaac과 robot1 Nav2 기동은 [세션 기록](../../docs/SESSION_2026-12-12.md)의 PoC 2 절차를 따른다.
   도메인 151에서 해당 기동 명령은 검증 필요. 실제 장비는 제외한다.
2. **환경**. 브리지·Nav2·RMF·관측 셸이 모두 도메인 151, LOCALHOST 및 동일 Fast DDS
   loopback 프로필을 쓰도록 확인한다. `env_poc.sh`가 141을 설정하므로 이후에 151을 지정한다.
3. **측위**. clock publisher 1개와 전진, Nav2 lifecycle active, map→base_link,
   filtered odom, RViz/지도 초기 자세 및 정지 상태를 확인한다.
4. **관측 등록**. RMF를 observe_only로 올리고 robot1 등록과 online을 확인한다.
   TF 순간 stale은 JSONL의 clock 진행, TF stamp/age, odom wall/sim age와 같은 구간의
   어댑터 TF_POSE 전환 로그를 대조한다. 현재 원인 미확정.
5. **이동 직전**. 실제 지도와 waypoint 좌표/yaw, fleet/graph, 경로, 허용 오차,
   MoveTo 서버, 활성 task/goal 부재, 관제 명령 소유권·예약을 모두 확인한다.
   전체 게이트의 도구 연동은 미완료. move/cancel CLI는 현재 명령을 발행하지 않는다.
6. **정상 이동 시험**. 위 게이트와 검증된 명령 경로 준비 뒤 명시된 robot1/waypoint에 한 건만 요청한다.
   task 수락, activity 및 goal UUID, map pose 변화, SUCCEEDED/true, 위치·방향 오차,
   RMF completed를 대조한다. 실제 명령 발행 경로는 검증 필요.
7. **취소 시험**. 이동 중 동일 task를 취소하고 ACK, 동일 task/goal 종결, 후속 goal 부재,
   TF·odom의 fresh 정지 구간 및 예약 전이를 확인한다. 실제 취소 명령 경로는 검증 필요.
8. **중단과 복구**. 불명확하면 신규 intake 차단 및 예약 유지. clock reset이면 Nav2
   재시작 후 재측위하고 clock/TF/odom 및 기존 task/goal을 다시 대조한다.
9. **FSM 복귀와 정리**. 동일 task/goal 종결, 정지 및 예약 정합을 확인한 뒤 해당 RMF와
   관제를 내리고 `move_backend:=fsm`으로 관제를 재시작한다. 시험에서 소유한 컨테이너와
   프로세스만 종료한다. 불명확한 상태에서 자동 fallback 금지.

관측 및 저장. 아래 명령은 Fake 센서 환경에서 검증했다. Isaac 연결은 검증 필요.

```bash
source /opt/ros/jazzy/setup.bash
source scripts/env_poc.sh
export ROS_DOMAIN_ID=151 PYTHONDONTWRITEBYTECODE=1 PYTHONPATH="$PWD:${PYTHONPATH:-}"
runtime=$(mktemp -d /tmp/poc3.XXXXXX)
python3 tools/l1_validation/verify_poc3.py observe --seconds 30 > "$runtime/robot1.jsonl"
python3 tools/l1_validation/verify_poc3.py report --trace "$runtime/robot1.jsonl" > "$runtime/report.json"
python3 tools/l1_validation/verify_poc3.py preflight --seconds 10 > "$runtime/preflight.jsonl"
```

preflight 종료 코드 1은 미완료 판정이다. RMF 이벤트, Action 결과 및 pose/odom,
예약 전이를 시간과 함께 runtime에 저장한다. Git에는 검토한 요약만 기록한다.

## 최종 고정 기준과 실행 순서

이 절이 위의 3차 절차보다 우선한다. 협동3 `5a536899443a129df97344d06e6197abee050447`,
repair_rmf 안정 코드와 통합 계약 `aa9d042e57eb4dbd11ce41a422f6a2f7c737f856`. 안정판 Isaac 절차는 도메인 **141**이다.
다음 GPU 기동·실환경 연결 명령은 검증 필요. 안정 ROS/RMF 의존성이 설치된 별도
GPU runtime에서 실행한다. 이미 준비된 환경은 해당 경로를 그대로 지정한다.

### 1. 별도 작업 경로 준비와 Isaac 기동

```bash
export W=$(mktemp -d /tmp/poc3-gpu.XXXXXX)
git clone -b feat-26-rmf-level1 https://github.com/CHOI-510/rokey10_b2_3rd_project.git "$W/coop"
git clone -b agent/l1-integration https://github.com/CHOI-510/repair_rmf.git "$W/stable"
git clone -b agent/l1-validation https://github.com/CHOI-510/repair_rmf.git "$W/validation"
git -C "$W/coop" checkout --detach 5a536899443a129df97344d06e6197abee050447
git -C "$W/stable" checkout --detach aa9d042e57eb4dbd11ce41a422f6a2f7c737f856
source /opt/ros/jazzy/setup.bash
colcon --log-base "$W/log" build --base-paths "$W/coop" "$W/stable" --build-base "$W/build" --install-base "$W/install"
"$W/stable/scripts/prepare_isaac_robot1.sh" "$W/coop" HEAD "$W/isaac_robot1"
"$W/stable/scripts/isaac_stack.sh" up "$W/isaac_robot1" "$W/install" "$W/isaac-log"
```

공통 환경은 별도 터미널에서 동일한 `W`를 export한 뒤 아래를 실행한다.
Nav2 lifecycle 7개, clock, AMCL 지도 정합 및 초기 자세, TF/odom을 확인한다.

```bash
source /opt/ros/jazzy/setup.bash
source "$W/install/setup.bash"
source "$W/stable/scripts/env_poc.sh"
export PYTHONDONTWRITEBYTECODE=1
python3 "$W/validation/tools/l1_validation/verify_poc3.py" observe --seconds 30 > "$W/observe.jsonl"
python3 "$W/validation/tools/l1_validation/verify_poc3.py" report --trace "$W/observe.jsonl" > "$W/observe-summary.json"
```

### 2. 두 번째 독립 실측 후 graph 생성

1. 기존 `charge_A`에서 정지한 robot1의 USD `/World/robot1/base_link` world pose와
   ROS map pose를 저장한다. map의 **평행이동과 회전**은 서로 떨어진 고정 표식 두 곳의
   scene/map 대응으로 확인하고, 별도 표식으로 잔차를 확인한다. 한 점만 맞으면 방향과
   원점 정합을 확정할 수 없다. USD stage 단위와 up-axis도 기록한다.
2. 목표는 기존 관제에서 사용할 실제 정비소 지점으로 고른다. 승인된 Isaac 장면에서
   그 지점의 robot1 base_link 기준 정차점을 읽기 전용으로 계측한다. 예를 들어,
   원본 USD에 손대지 않고 별도 scene marker 또는 정지한 robot1의 world transform을
   Isaac UI에서 기록한다. stage/prim 경로, world XYZ·yaw, map XY·yaw, 사용한 정합 근거와
   검토자를 보존한다. RViz에서 map과 scan 정합, 목표 heading, 양방향 통과 여유를 대조한다.
3. 계측으로 얻은 map XY만 JSON에 넣는다. 현재 확보한 지점만 아래 명령으로 지도에
   투영해 검사할 수 있다. 성공해도 graph 승인이나 위치 추정 성공을 뜻하지 않는다.

```bash
python3 "$W/validation/tools/l1_validation/prepare_graph.py" \
  --map "$W/coop/repair_navigation/maps/shop.yaml" --measured "$W/measured.json" --inspect
```

**현재 중단 지점**. `charge_A` 외 독립 실측 및 양방향 경로 검토가 완료될 때까지
이동을 차단한다. 좌표는 map 프레임으로 계측해 `$W/measured.json`에
`{"charge_A":[x,y],"<실측 이름>":[x,y]}` 형태로 보관한다.
YAW는 별도의 목표 방향 근거로 기록한다. 정적 검사는 지도상의 두 끝점과 graph
구조를 확인한다. 통과 구간, footprint, 장비 구역 및 Nav2 costmap은 현장에서 검토한다.

```bash
read -r -p '실측 waypoint 이름: ' WAYPOINT
MAP="$W/coop/repair_navigation/maps/shop.yaml"
GRAPH="$W/isaac.graph.yaml"
python3 "$W/validation/tools/l1_validation/prepare_graph.py" --map "$MAP" --measured "$W/measured.json" --destination "$WAYPOINT" --write "$GRAPH" --reviewed-route
python3 "$W/validation/tools/l1_validation/prepare_graph.py" --map "$MAP" --measured "$W/measured.json" --destination "$WAYPOINT" --check "$GRAPH"
```

Isaac 전용 fleet YAML은 `$W/isaac.fleet.yaml`에 준비한다. robot1 charger, fleet 이름,
footprint와 실제 경로를 대조한다. 관제의 목적지 이름·좌표도 graph와 일치해야 한다.
Fake fixture를 실주행 설정으로 사용하지 않는다.

### 3. RMF 관측 및 판정

공통 환경을 적용한 개별 터미널에서 각 명령을 실행한다. adapter timeout은 경로 검토로 확정한다.

```bash
ros2 run rmf_traffic_ros2 rmf_traffic_schedule --ros-args -p use_sim_time:=true
```
```bash
ros2 run repair_rmf task_state_relay
```
```bash
read -r -p '검토한 goal timeout(초): ' GOAL_TIMEOUT
ros2 run repair_rmf adapter --ros-args -p use_sim_time:=true -p pose_source:=tf -p observe_only:=true -p fake_battery_soc:=1.0 -p "goal_timeout_sec:=$GOAL_TIMEOUT" -p "graph_file:=$W/isaac.graph.yaml" -p "fleet_file:=$W/isaac.fleet.yaml" -p server_uri:=ws://127.0.0.1:7878/_internal
```
```bash
python3 "$W/stable/scripts/poc3.py" preflight --graph "$W/isaac.graph.yaml" --measured "$W/measured.json" --out "$W/evidence"
```

PASS 이후에도 RMF online, 활성 task/goal 부재, 의도한 단일 관제 소유권,
예약과 인터락을 직접 대조한다. 권한 전환은 관측 adapter를 종료하고 같은 설정에
`observe_only:=false`를 지정해 재기동한다. 관제 결합 자체는 Isaac 미검증이다.

```bash
ros2 launch repair_bringup pc_b.launch.py move_backend:=rmf rmf_pose_source:=tf "db_path:=$W/poc3.db"
```

각 시험 전에 독립 터미널에서 아래 watch를 시작하고 READY 뒤 승인된 관제에서 한 건만
요청한다. 취소 시험은 별도 주행에서 동일 관제 작업을 취소한다.

```bash
read -r -p '검토한 X Y YAW: ' X Y YAW
python3 "$W/stable/scripts/poc3.py" watch --mode move --target "$X" "$Y" "$YAW" --out "$W/evidence"
python3 "$W/stable/scripts/poc3.py" watch --mode cancel --target "$X" "$Y" "$YAW" --out "$W/evidence"
```

watch는 관측 창의 새 task와 goal을 비교한다. 별도의 RMF booking/activity/goal
연결 증거와 관제 예약을 함께 남긴다. PASS가 없거나 증거가 모호하면 다음 요청을 차단한다.
정상 정지 확인 및 FSM 전환은 위의 8–9단계를 따른다. 각 프로세스는 소유 터미널에서
종료하고 Isaac/Nav2는 아래 명령으로 정리한다.

```bash
"$W/stable/scripts/isaac_stack.sh" down "$W/isaac_robot1" "$W/install" "$W/isaac-log"
```

### 4. 초기 위치, 정지 및 재시작 판정

보조 점검은 아래 명령으로 저장한다. 종료 코드 1은 보조 도구가 출발을 승인하지 않는다는
뜻이다. `frame_chain_observed`에서 map→odom과 odom→base_link를 확인하고, `amcl`의
frame·stamp·covariance를 RViz scan 지도 정합과 함께 확인한다. AMCL 정지 중 재발행은
필수 조건이 아니다. map→odom이 미래 stamp를 갖는 경우 AMCL transform tolerance와
합성 TF freshness를 대조한다. 단일 `stationary_sample`은 정지 시험 합격 근거로 삼지 않는다.

```bash
python3 "$W/validation/tools/l1_validation/verify_poc3.py" preflight --seconds 15 > "$W/preflight-initial.jsonl"
```

| 시나리오 | PASS 증거 | 중단 조건 |
|---|---|---|
| 초기 위치 | 독립 USD/map 정합 후 초기 map pose와 yaw가 정한 허용 범위 안에 있고, AMCL·TF·odom 및 Nav2가 준비됨 | 틀린 frame, 시계 역행, stale 또는 지도 불일치 |
| 목표 이동 | 같은 robot1 booking/activity/goal, 실제 위치 변화, SUCCEEDED/true, 위치·방향 오차 충족, RMF completed | 식별 불가, 실패/시간 초과, 근거 누락 |
| 취소와 정지 | 동일 request/goal의 취소 수락과 terminal, 새 goal 없음, 관측 구간의 fresh TF 변위와 odom 속도가 정지 기준 이내 | goal 또는 task 종결 미확인, stale, 속도/변위 초과 |
| 재시작 | 종료 전 위치·상태 기록. 재기동 후 clock 진행, Nav2 active, 새 측위와 TF/odom, 기준 pose 비교, 활성 task·goal 부재를 모두 재확인 | 오래된 측위만 있음, pose 변동 원인 미확정 또는 기존 작업의 종결을 확인할 수 없음 |

재시작 시험은 이동이 이미 종결되고 정지가 검증된 상태에서 수행한다.
같은 `up`/ `down` 명령으로 전용 Isaac/Nav2만 재기동하고 필요시 새 초기 측위를 한다.
adapter는 관측 전용으로 유지한다. 새 terminal에서 위 명령의 출력명을
`preflight-after-restart.jsonl`로 바꿔 새 trace를 저장한다.
안정 baseline에는 진행 중 작업의 재시작 복구 보장이 없다.

## 세션 종료 시 출발 상태

**BLOCKED**. 기존 `charge_A`의 지도 셀 확인까지 완료했다.
두 번째 실측과 양방향 경로 검토가 완료되면 2절의 검사로 재개한다.
Isaac 초기 위치, 이동, 취소·정지 및 재시작 판정은 승인된 GPU 세션에서
수행한다. 위 명령과 판정 기준을 사용하고 관측 기록은 별도 runtime에 저장한다.
