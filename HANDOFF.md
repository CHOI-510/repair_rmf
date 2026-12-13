# A02 · 작업 재개 및 복원

| 항목 | 값 |
|---|---|
| 담당 | A02 · Open-RMF L2 Traffic Integration |
| worktree | `/home/eunjeong/rmf_sprint_A/worktrees/A02` |
| 브랜치 | `local/rmf-l2-20261213` |
| 최초 HEAD | `564c44079486e7fce3ea0822ba70bdafc59d9628` |
| 저장 요청 수신 시 HEAD | `180c516356e1f89d91d48dd1ed7e9d6836bc9f5e` |
| 구현 커밋 | `5edef3133d2ae44cccf66f3f4d34a086f0166d1f` |
| TF 회귀 fixture 커밋 | `62619b6b16ff71847114678d7cb9aba488bd7c9a` |
| 종료 HEAD | 보존 폴더의 `HEAD.txt`, `HANDOFF.md`, `git bundle list-heads a02.bundle`에 기록 |

변경 파일은 본체 `repair_rmf/adapter.py`, `traffic.py`, `schedule_gate.py`, `zone_lanes.py`, `package.xml`, `tests/test_{traffic,pose_status,zone_lanes}.py`, `tools/l2/`, `REPORT.md`, `docs/NEXT_STEPS.md`, 이 파일이다. 보존 폴더의 `changed-files.tsv`에 전체 목록을 기록한다.

## 테스트

- PASS · 본체 단위 23개, L2 단위 8개, Jazzy 패키지 빌드.
- PASS · 실제 RMF Schedule + 본체 Adapter + CPU/TimedFake L2 E2E 8개. 양방향 병목에서 itinerary 충돌, Notice·Conclusion·Ack, 양보 대기 1.20초, 승인 revision으로 재개, 최소 간격 2.278 m 및 두 작업 완료를 확인했다. 이동 중 재협상, Lane Closure, 승인 지연, 종결 지연, 미해결 협상, 취소와 오프라인을 실행했다.
- PASS · 기존 CPU/Fake PoC 1 E2E 5개.
- FAIL 이력 · 초기 재현에서 RMF가 사전 우회를 선택해 협상이 발생하지 않았다. 이후 fixture가 필요시 Schedule에 실제 충돌 itinerary를 제출하도록 수정했고 최종 양방향 PASS는 주입 없이 충돌했다. TF stale 회귀의 첫 실행은 테스트 객체의 로봇 이름 필드가 빠져 실패했다. fixture를 수정한 뒤 본체 단위 23개를 다시 실행했다.
- 미검증 · 협동3 관제 결합 양방향 병목, 실측 그래프, RMF 재시작 시 권한 복원, Isaac/GPU/실장비.

## 보존 파일

보존 폴더는 `/home/eunjeong/rmf_sprint_A/worktrees/A02/evidence/a02-20261213`이다. 다른 컴퓨터에는 이 폴더를 복사한다.

- `a02.bundle`은 최종 A02 브랜치 전체 이력을 담는다. `a02-checkpoint.bundle`은 저장 요청 수신 시점 이력이다.
- `a02-from-base.patch`는 최초 SHA 대비 전체 binary patch다. 새 파일도 포함한다.
- `pre-save-working-tree.patch`, `final-working-tree.patch`는 각각 저장 전·후 미커밋 binary patch다. 두 시점 모두 비어 있다. `pre-save-untracked.paths`, `final-untracked.paths`도 비어 있다. `tf-test-fixture-before-commit.patch`는 회귀 fixture 수정 직전의 미커밋 변경을 보관했다.
- `a02-test-evidence.tar.gz`는 CPU 테스트 원본, PASS/FAIL 콘솔, Schedule/pose 관측 및 빌드 로그를 담는다. 증거와 실행 로그는 로컬 보존 폴더에 둔다.

## 다른 컴퓨터에서 복원

```bash
save=/absolute/path/to/a02-20261213
(cd "$save" && sha256sum -c SHA256SUMS)
git clone --branch local/rmf-l2-20261213 "$save/a02.bundle" repair_rmf-a02
test "$(git -C repair_rmf-a02 rev-parse HEAD)" = "$(cat "$save/HEAD.txt")"
git -C repair_rmf-a02 status --short --branch
```

기준 SHA를 보유한 별도의 복원 worktree에서는 patch로 내용만 복원할 수 있다.

```bash
git worktree add -b local/a02-patch-restore ../repair_rmf-a02-patch 564c44079486e7fce3ea0822ba70bdafc59d9628
git -C ../repair_rmf-a02-patch apply --check "$save/a02-from-base.patch"
git -C ../repair_rmf-a02-patch apply "$save/a02-from-base.patch"
```

## 다음 재개 작업

통합 담당자에게 `a02.bundle`과 [검증 보고서](REPORT.md)를 전달한다. 먼저 기존 FSM 기본값과 협동3 예약·구역 잠금·D7 경계를 유지한 채 관제 포함 CPU/Fake E2E를 재현한다. Strict 동시 주행을 검토할 때는 승인 itinerary를 소비하는 백엔드와 실측 graph가 필요하다.

## A02 후속 세션 · 협동3 예약 계약

재개 기준은 `b5cb25b`, 협동3 읽기 전용 검증 기준은 `6fdbeda302981981e42e6bb790f99a25b081368c`다. 재개 세션의 별도 번들과 패치는 `evidence/a02-resume.3uCZ9V1M/portable`에 있다. 기존 `evidence/a02-20261213`은 이 문서 앞부분에 기록한 이전 세션의 보존본이다. 후속 번들과 SHA-256 체크섬을 사용하면 새 HEAD를 복원할 수 있다. `a02-from-b5cb25b.patch`는 후속 변경분, `a02-from-base.patch`는 최초 `564c440` 기준 전체 패치다.

협동3 회귀 및 RMF 결과는 [NEXT_STEPS](docs/NEXT_STEPS.md)를 참조한다. 다음 명령은 A01 고정 커밋을 별도 디렉터리로 복제하고 실제 Jazzy Schedule 및 CPU Fake로 권한 복구를 재현한다.

```bash
out=$(mktemp -d /tmp/a02-control.XXXXXXXX)
mkdir "$out/coop"
git -C ../A01 archive 6fdbeda302981981e42e6bb790f99a25b081368c | tar -x -C "$out/coop"
docker run --rm --network none --user "$(id -u):$(id -g)" \
  -e HOME=/tmp -e ROS_HOME=/tmp/a02-ros -e PYTHONDONTWRITEBYTECODE=1 \
  -v "$out:/out" -v "$PWD:/rmf:ro" --entrypoint bash repair-rmf:jazzy -c '
    set -eo pipefail
    source /opt/ros/jazzy/setup.bash
    cd /out
    colcon --log-base /out/log build --base-paths /out/coop /rmf \
      --build-base /out/build --install-base /out/install --packages-up-to repair_bringup repair_rmf
    source /out/install/setup.bash
    source /rmf/scripts/env_poc.sh
    unset FASTRTPS_DEFAULT_PROFILES_FILE
    python3 -u /rmf/tests/control_restart_e2e.py /out/restart
  ' 2>&1 | tee "$out/console.log"
```

## A02 sim-time TF 통합 후보 · GPU PC 인계

기준 `6ab726f`, L1 sim-time 및 TF 동작 출처 `f04d7ec`. 후보 SHA와 번들은 `evidence/a02-sim165/candidate/HEAD.txt` 및 `a02-sim165.bundle`에 있다. GPU PC에서는 체크섬을 확인한 뒤 별도 경로에 번들을 clone한다.

CPU 검증은 네트워크가 격리된 Jazzy 이미지, domain 165, LOCALHOST 및 전용 ROS_HOME을 사용했다. 실제 Open-RMF Schedule, 두 TF/Odometry TimedFake, 동일한 synthetic ROS clock에서 양보, 이동 중 계획 교체, 취소 및 진행하지 않는 `/clock`을 검증했다. [측정 및 남은 범위](docs/NEXT_STEPS.md)

GPU PC 관측 실행은 아래 변수를 현재 checkout의 검증용 파일로 설정하고, 네임스페이스별 `tf`, `tf_static`, `odometry/filtered`, 최초 `amcl_pose`(map), 공유 `/clock`을 먼저 확인한다. Adapter 및 Schedule은 같은 ROS 시간을 사용해야 한다.

```bash
export ROS_DOMAIN_ID=165 ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST
export ROS_HOME="$(mktemp -d /tmp/a02-gpu-165.XXXXXXXX)"
ros2 run rmf_traffic_ros2 rmf_traffic_schedule --ros-args -p use_sim_time:=true
# 별도 셸에서 위 환경과 동일한 ROS_HOME 값을 사용한다.
ros2 run repair_rmf adapter --ros-args \
  -p use_sim_time:=true -p pose_source:=tf -p observe_only:=true \
  -p robots:=robot1 -p graph_file:="$GRAPH_FILE" -p fleet_file:="$FLEET_FILE"
```

관측에서는 `TF_POSE fresh`, 두 시계의 시간축, odometry stale 및 clock pause 시 offline을 확인한다. ROS clock 역행 시 기존 RMF 시간축을 폐기하기 위해 Adapter를 재시작해야 한다. Schedule도 같은 새 시간축에서 시작한다. 관제 원장을 사용하는 실행은 기존 SQLite 경로 및 검증된 zone↔lane 파일을 `ownership_db`와 `zone_lanes_file`에 지정한다.

Strict 실행의 전제는 두 로봇 각각에 승인된 `/<robot>/l2_itinerary`의 계획·revision·출발 시각·경유점을 실제로 실행하고 취소 종결을 보고하는 MoveTo 백엔드다. 기존 Nav2/Isaac MoveTo에 해당 계약을 구현하고 검증하기 전에는 위 관측 구성을 사용한다. Isaac 구동, TF·odom 실측 정합, sim reset 후 Nav2 복구, 실제 MoveTo의 itinerary 추종 및 정지 거리 검증은 GPU PC에서 남아 있다.

### Schedule 단독 장애와 관제 연결 확인

Schedule 단독 재시작을 포함한 후속 SHA, 번들, patch 및 증거는 `evidence/a02-sim165/portable`에 있다. 같은 domain 165 구성에서 Schedule이 UUID 또는 DDS writer를 바꾸면 strict Adapter가 해당 세션의 승인 및 미결 명령을 폐기한다. 새 Schedule에 미러가 동기화된 뒤에도 새 Direct 요청을 차단한다. 정지·Action 종결과 관제 원장 권한을 확인하고 Adapter를 새 세션으로 띄운다.

실제 A01 관제 연결 실험에서 로봇 두 대의 소환 접수 후 첫 booking만 RMF에 제출됐다. 두 번째는 기존 단일 transit에서 대기했다. 기존 관제 구역 인터락과 예약 권한을 유지한 채 strict 동시 주행을 하려면, 관제에서 동시 transit 및 구역별 진입을 관리하는 계약이 필요하다.

CPU 재현은 `repair-rmf:jazzy`의 격리 컨테이너에서 고정 A01 overlay를 source 하고 `ROS_DOMAIN_ID=165`, `ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST`, 전용 `ROS_HOME`, `PYTHONPATH=/rmf:/rmf/tools/l2:$PYTHONPATH`로 아래 시험을 실행한다.

```bash
python3 -u tools/l2/verify.py --sim-tf --scenario bidirectional --evidence /out/bidirectional
python3 -u tools/l2/verify.py --sim-tf --scenario moving-replan --evidence /out/moving-replan
python3 -u tools/l2/verify.py --sim-tf --scenario moving-cancel --evidence /out/moving-cancel
python3 -u tools/l2/verify.py --sim-tf --scenario moving-clock-pause --evidence /out/moving-clock-pause
python3 -u tools/l2/verify.py --sim-tf --scenario moving-schedule-restart --evidence /out/schedule-restart
```

## A02 · Nav2 명령 계약 및 DB v8 인계

재개 기준 `9577cee`, A01 기준 `d82af4f`. [Adapter 계약](docs/L2_ITINERARY_CONTRACT.md), [JSON fixture](tools/l2/contracts/nav2-command-v1.json), `tools/l2/contracts/command_fake.py` 및 두 contract 테스트를 A01에서 사용할 수 있다. 통합 후보의 SHA와 bundle·patch·증거는 `evidence/a02-nav2-contract/portable`에 있다. `contract-first`의 이전 스냅샷은 계약 초안의 보존본이다. 최신 인터페이스에는 Action 결합 만료 필드가 포함된다.

v8 원장 실험은 A01 고정 커밋의 `repair_database`를 별도 복사해 PYTHONPATH에 추가하고 domain 165 CPU 컨테이너에서 실행한다.

```bash
export ROS_DOMAIN_ID=165 ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST
export ROS_HOME="$(mktemp -d /tmp/a02-nav2-165.XXXXXXXX)"
export PYTHONPATH="$PWD:$PWD/tools/l2:/path/to/a01-snapshot/repair_database:$PYTHONPATH"
python3 -m pytest -q tools/l2/contracts/test_command.py tools/l2/contracts/test_v8_permit.py
python3 -u tools/l2/verify.py --sim-tf --command-v1 --v8-ledger --scenario moving-replan --evidence /out/strict-v8
```

Nav2 백엔드는 기존 MoveTo 타입의 goal UUID로 v1 명령과 결합해야 한다. `l2_path_tolerance_m` 및 로컬 stop/clock watchdog은 실제 구동 전에 검증한다. DB v8 단일 final-XY permit을 strict 교체에 사용하는 구성은 시작할 수 없다.
