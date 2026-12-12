# L1 Observer 및 GPU preflight 검증

## 기준과 결함

| 소스 | fetch 후 고정 SHA |
| --- | --- |
| 데스크탑 QA | `31374dcb914700404a0f5ff5abb1fe38f43d16fd` |
| L1 validation | `9298b748eecc6435f49606d7399d60d7b459bf86` |
| L1 integration | `aa9d042e57eb4dbd11ce41a422f6a2f7c737f856` |
| 협동3 L1 | `5a536899443a129df97344d06e6197abee050447` |

기존 validation CLI의 `tools/l1_validation/preflight.py`는 `repair_rmf.tf_pose`에서 정지 판정 상수를 가져왔다. validation의 해당 모듈에는 `STILL_ANGULAR`와 `STILL_LINEAR`가 없다. integration의 `repair_rmf/tf_pose.py`에는 두 상수(0.05 rad/s, 0.02 m/s)와 clock 값 전진 확인, 선택적 filtered odom freshness 및 속도 판정이 있다. validation 모듈은 같은 clock stamp 수신에도 wall 수신 시각을 갱신하며 그 odom 경로가 없다.

Python이 먼저 찾는 `repair_rmf` 패키지가 결과를 결정했다. 단독 validation checkout에서 자동으로 상수가 공급되지 않고, Jazzy underlay를 source해도 validation의 TF API가 바뀌지 않는다. 통합 소스 또는 통합 overlay를 먼저 찾을 때 기존 도구가 통과한 이유다.

후속 브랜치는 통합 TF 모듈과 Observer를 한 패키지에 포함한다. 소스 진입점은 자신의 checkout에서 패키지를 읽고, 설치된 진입점은 동일 overlay의 패키지를 읽는다. 기존 임계값이나 본체 adapter 동작은 수정하지 않았다. `observe`, JSONL 및 `report` 동작을 유지하고, preflight에 실제 판정과 종료 코드를 추가했다.

## GPU 게이트

두 charge waypoint와 graph의 모든 waypoint에 출처가 있는 측정과 검토된 장면/map 변환이 필요하다. 측정 및 graph 각각을 shop trinary raster에 투영하고, 좌표 불일치·미점유 확인 실패·누락·동일 충전 셀을 차단한다. 라이브 판정에는 전진하는 단일 ROS clock, fresh composited TF와 두 구간, 초기화된 map AMCL pose, fresh filtered odom과 정지 표본, 7개 lifecycle active 및 MoveTo 서버 발견이 필요하다. 센서 샘플과 판정 이유는 JSONL로 보존한다. [GPU 노트북 인계](GPU_HANDOFF.md)에 증거 파일 형식과 명령을 정리했다.

실제 `charge_B`는 **BLOCKED**다. 실제 waypoint나 graph를 만들지 않았다. 합성 PASS 좌표는 시험 fixture 안에만 있다.

## 재현

```bash
scripts/verify_observer_preflight.sh ~/repair_rmf_ws/coop repair-rmf:jazzy
```

Docker `--network none`, container-local domain 141 및 LOCALHOST를 사용한다. `results.tsv`, 단계별 로그, preflight JSONL, Fake E2E 증거는 스크립트가 출력하는 고유 /tmp 경로에 저장된다.

## 실행 결과

| 판정 | 실행과 결과 |
| --- | --- |
| PASS | Jazzy/협동3 overlay에서 12개 패키지 빌드. 설치 CLI 진입점 확인. |
| PASS | 단위 테스트 29건, 협동3 계약 26건. 별도 기존 validation TF 장애 및 tf2 네임스페이스 회귀 6건. |
| PASS | 격리 ROS fixture 3건. Jazzy underlay만 사용한 독립 소스 관측 및 보고, 합성 실측과 Fake 센서의 PASS, 동일 Fake 환경에서 charge_B 증거만 빠진 BLOCKED와 종료 코드 1. |
| PASS | 고정 협동3 shop 지도 읽기 및 설치 CLI의 BLOCKED 재현. 실제 증거와 승인된 graph를 전달하지 않았으므로 charge_A와 charge_B 모두 증거 입력 누락으로 표시된다. |
| PASS | PoC 1 Fake E2E 5건과 정상 종료. FSM/RMF 각 4건의 Fake 동작, sim-time TF 이동·취소·장애·복구 동작을 재검증. |
| PARTIAL | FSM/RMF Fake 하네스의 일부 노드에 SIGINT exit -2가 남았다. Observer fixture는 3건 통과했고 종료 시 lifecycle 응답 전송 timeout 경고가 1건 있었다. |
| BLOCKED | 실제 charge_B 실측 및 route, GPU/Isaac, 실제 Nav2·MoveTo 실행, 실제 센서 정합. |

최종 런타임 코드 기준은 `1bcd7629c392ced74e94985d2d03eb12976b7cc7`다. [전체 실행 결과](/tmp/l1-observer-preflight.SIe2w3yE/evidence/results.tsv), [실제 shop 판정](/tmp/l1-observer-preflight.SIe2w3yE/evidence/shop-preflight.jsonl), [Observer fixture 로그](/tmp/l1-observer-preflight.SIe2w3yE/evidence/observer-fixture.log), [추가 TF 로그](/tmp/l1-observer-tf-regression.RJV7yBd0/results.log)는 로컬에 보존했다.

초기 실행에서는 `ros2 run`이 예상 종료 코드 1에 덧붙인 안내가 JSONL 검사를 깨뜨렸다. 재현기는 설치된 CLI 실행 파일을 직접 사용한다. 합성 PASS 실행의 최종 결과가 정상이어도 DDS 초기 탐색 중 AMCL 관측이 비어 있는 표본 때문에 fixture가 실패한 사례를 확인했다. 최종 판정에 사용한 표본을 검증하도록 fixture를 수정했다.

이전 실행의 sim-time 취소 watcher는 fresh 시작 pose 없이 READY를 표시한 뒤 이전 완료 UUID까지 집계해 실패했다. fresh 정지 시작 pose를 확보한 후 READY 직전에 수신된 goal/task 이력을 기준으로 잡도록 보강했다.

GPU, Isaac, 실제 NavigateToPose·MoveTo 또는 공유 ROS 프로세스에 접근하지 않았다. 검증 중 동작 요청은 격리 컨테이너 안의 기존 Fake 회귀에 한정했다.
