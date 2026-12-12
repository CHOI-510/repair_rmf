# RMF Level 1 재개 기록

2026-12-12 17시 갱신 (이슈 #26, 협동3 저장소). 시간 제한으로 PoC 2 를 중단하고 PoC 6 을 Fake 기준으로 먼저 구현했다.

## 상태

| 단계 | 상태 | 근거 · 범위 |
|---|---|---|
| PoC 1 Fake 한 대 | PASS | 이전 세션의 E2E 5 · 단위 4 ([NEXT_STEPS](NEXT_STEPS.md)). 이번에는 재실행하지 않음 (adapter.py 무변경) |
| PoC 2 Isaac 상태 | BLOCKED | 시간 제한으로 중단. 유효 /robot1/amcl_pose 미확보 |
| PoC 3 Isaac 이동 | BLOCKED | PoC 2 미통과 |
| PoC 4 두 대 교통 | BLOCKED | 미착수 |
| PoC 5 정비소 graph | BLOCKED | 실측 없음. 기존 fake.graph.yaml(charge_A ↔ test_goal) 재사용 |
| PoC 6 move_backend | PARTIAL | Fake robot1 의 소환 · 복귀 · 비상정지만. 아래 '미검증' 참조 |

## 기준과 산출물

- 협동3: origin/main 908e88130dc70ef3e2b53c9cdd56e1a8024026df 에서 딴 브랜치 `feat-26-rmf-level1` (Draft PR https://github.com/CHOI-510/rokey10_b2_3rd_project/pull/28 , Closes #26). main 은 수정 · 병합하지 않았다.
- 이 저장소: https://github.com/CHOI-510/repair_rmf (public).
- PR #19 인터락: 관제가 목적지 try_acquire 후에만 RMF 요청. 도착 또는 정지(RMF 작업 종결 + move_to goal 없음 + pose 정지) 확인 전에는 예약을 풀지 않고, 그동안 로봇 동선 구역 잠금을 거절.

## 검증 결과 (PoC 6)

| 검사 | 결과 |
|---|---|
| 협동3 ./test.sh | PASS · 111개 |
| RMF 없는 호스트에서 빌드 + ./test.sh --smoke (기본 fsm, Fake 4대, T001 SUCCESS) | PASS |
| 컨테이너 --network none: fsm 과 rmf 각각 소환 → 복귀 → 비상정지 정지 → 해제 후 도착 | PASS |

실행 기록은 협동3 브랜치의 `experiments/issue_026_rmf_backend/`. 원본 로그는 이 PC 의 ~/repair_rmf_ws/runtime/ 에만 있다 (Git 제외).

## 미검증 · 한계

- rmf 로 작업 전체 사이클(stock · tool_rack · lift tray)은 그래프에 없어 NOT TESTED. 다중 로봇 · 장비 fake 와의 동시 실행 · 작업 취소(E2E) · RMF 프로세스 중단 복구도 E2E 미검증 (취소와 정지 미확인 격리는 단위 테스트만).
- POC_PLAN 회귀 5(경로 중간 잠긴 구역): 우회 판단 없이 '동선 구역이 하나라도 잠기면 새 RMF 이동 보류'로 막는다. 실제 경로 · footprint 검증은 없다.
- 정지 확인은 amcl_pose 가 계속 나온다는 전제다. 실제 AMCL 은 정지 중 발행이 드물어 rmf 가 거절 · 격리될 수 있다. TF/odom 기반 확인이 필요하다.
- RMF 요청의 응답이 없으면 그 로봇은 격리된다. 로봇과 RMF 상태를 확인하고 관제를 재시작해야 풀린다.
- 관제 재시작 시 남아 있는 RMF 작업은 확인하지 않는다. RMF 도 함께 재시작한다.

## 다른 노트북에서 재현

필요: Ubuntu 24.04, Docker, git. /tmp 와 이 PC 의 로컬 이미지는 필요 없다. 호스트 APT 는 바꾸지 않는다.

~~~bash
mkdir -p ~/repair_rmf_ws/src && cd ~/repair_rmf_ws
git clone https://github.com/CHOI-510/repair_rmf.git src/repair_rmf
git clone -b feat-26-rmf-level1 https://github.com/CHOI-510/rokey10_b2_3rd_project.git coop
./src/repair_rmf/scripts/verify_control_backend.sh "$PWD/coop" "$PWD/runtime/e2e"   # 이미지 없으면 docker/Dockerfile 로 빌드
~~~

성공 기준: console.log 에 fsm · rmf 각각 PASS 4줄 (charge_B, charge_A, estop, resume). 2026-12-12 검증 PC 에서 docker/Dockerfile 로 새로 빌드한 이미지(repair-rmf:jazzy)로도 같은 8줄이 PASS 했다(다른 노트북에서는 아직 실행 안 함). RMF apt 버전은 고정할 수 없으므로 docker/Dockerfile 주석의 버전과 비교한다.

## PoC 2 재개 지점

이번 세션: robot1 단독 · 장비 비활성 복사본을 만들고(scripts/prepare_isaac_robot1.sh) headless Isaac 을 띄웠으나, 장면 준비 로그가 나오기 전 약 1분 만에 중단했다. Nav2 는 띄우지 않았고 측정값은 없다. 내가 띄운 프로세스는 종료했다.

~~~bash
# 협동3 장면 USD(팀 드라이브/git 포함)와 ~/isaacsim 필요
colcon --log-base runtime/coop/log build --base-paths coop --build-base runtime/coop/build --install-base runtime/coop/install
./src/repair_rmf/scripts/prepare_isaac_robot1.sh coop HEAD runtime/isaac_robot1
./src/repair_rmf/scripts/isaac_stack.sh up runtime/isaac_robot1 runtime/coop/install runtime/poc2
source src/repair_rmf/scripts/env_poc.sh && ./src/repair_rmf/scripts/probe_robot1.py --seconds 20 --out runtime/poc2/probe.json
./src/repair_rmf/scripts/isaac_stack.sh down runtime/isaac_robot1 runtime/coop/install runtime/poc2
~~~

isaac_stack.sh · probe_robot1.py 는 끝까지 실행해 본 적이 없다. 확인할 것: /clock 진행, scan · odom · TF, /robot1/amcl_pose 의 frame · stamp · QoS. 스캔이 없으면 협동3 #22 의 `--physics-lidar` 옵션(isaac_stack.sh up 뒤에 인자로 추가)을 비교한다. 통과 전에는 이동 명령을 내지 않는다.
