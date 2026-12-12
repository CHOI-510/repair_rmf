# L3 Recovery and Multi-Robot Reliability

종합 결과 **PARTIAL**. CPU/Fake 장애 주입 및 격리 검사 9건에서 **4 PASS · 5 FAIL**. 기존 원장·장비 잠금·소유권 회귀 검사 25건은 **PASS**.

- repair_rmf 기준 `origin/agent/l23-integration` `f04d7ecf17e22c8830c18da560ddfcf20a5f778e`
- 관제 코드 읽기 전용 기준 `4bd9bc195262c7e99df352f561a054017c4489a4`
- Docker 이미지 `repair-rmf:jazzy` `sha256:9b04c567fa221b3a5dfd47ab6f1549deda221c00cf5be224f008c1ad28ed1d51`
- Docker `--network none`, `ROS_DOMAIN_ID=141`, `ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST`

## D7 로봇별 상태

| 범위 | 결과 | 관측 |
|---|---|---|
| robot1 Offline, 미확인 주행 없음 | PASS | robot2 Fake 이동 구간에 robot1 작업 취소 신호와 예약 해제를 주입했다. robot2의 예약·Booking·활성 목표가 유지됐고 robot2가 도착했다. |
| robot1 Offline, 정지 미확인 | FAIL | robot1의 transit 격리 중 `Reservations.start_transit('robot2')`가 False였다. 현재 관제는 fleet 전체에서 transit 한 대를 허용한다. |

첫 검사는 Fake Offline 설정, task-local 취소 신호, 작업 종결 기록 및 `release_all` 호출을 각각 주입했다. ROS 취소 서비스와 실제 오프라인 감지는 BLOCKED다. 취소 서비스가 예약을 자동 해제한다는 근거로 이 결과를 사용하면 안 된다.

## D11 장애 지점

| 지점 | 결과 | 복구 후 관측 |
|---|---|---|
| 01 접수 기록 직후 | PASS | 미완료 작업 CANCELED. Booking과 제출 0건. |
| 02 Booking 생성 직후 | PASS | 원장에 Booking ID가 아직 없었다. Fake relay 라벨에서 같은 ID를 회수하고 Fake Booking을 취소했다. 종결·정지 확인 후 원장을 닫았다. |
| 03 Executor 전달 직후 | PASS | 활성 Fake 이동 목표가 남아 있으면 원장과 transit을 유지했다. Fake 목표의 취소 확인 후에만 해제했다. |
| 04 장비 실행 중 | FAIL | 지게차 구역 잠금 복원과 명령 재전송 0건을 확인했다. 관제는 장비를 FAILED로 표시했고 실행 중이던 목표의 취소나 재조회를 요청하지 않았다. |
| 05 작업 완료 직후 | FAIL | Fake 이동은 완료됐으나 최상위 작업의 성공 기록 전이라 DB 작업이 CANCELED가 됐다. 로봇 표시는 충전소로 초기화됐다. |
| 06 DB 반영 직후 | FAIL | 최상위 작업 SUCCESS 및 완료 Booking 원장은 유지됐다. Fake pose는 stock인데 관제 위치 표시는 charge_A였다. |
| 07 Booking 해제 직전 | FAIL | 같은 완료 Booking이 유지됐고 재전송은 없었다. 원장 최종 결과는 `completed` 대신 `stopped`가 됐고 관제 위치 표시는 charge_A였다. |

테스트 훅이 커밋된 SQLite와 Fake 외부 상태를 복제한다. 이후 원래 실행을 정상 정리하고, 복제 DB에서 새 관제 객체와 장비 관리자 및 RMF 백엔드를 생성한다. 05·06은 외부 작업 완료 기록, 07은 내부 RMF 이동 원장 해제 경계다. 이 경계의 순서는 07 → 05 → 06이다. Executor의 접수와 진행은 Fake I/O가 모델링한다. 복구 시 `_confirm_stop`은 테스트가 명시적으로 호출했다. 무인 자동 해제는 검증 범위 밖이다.

모델에서 열린 Booking의 ID 회수, 재시작 시 제출 및 중복 실행 0건, 해제된 Booking의 기존 소유권 가드 거절, 두 번째 기동 시 원장 유지, robot2로의 취소 미전파를 확인했다. D11에서 robot2는 대기 상태였다. 작업 중인 robot2의 관제 재시작, 실제 RMF와 DDS, ROS 서비스 취소, RMF 프로세스 동시 재기동, 외부 클라이언트의 WorkRequest 중복 제출, Isaac 및 실장비로의 일반화는 **BLOCKED**다.

## 코드 범위와 증거

관제 결함 재현 지점은 읽기 전용 협동3의 `RepairDB`, `ScenarioRunner`, `EquipmentManager`, `RmfBackend`, `Reservations`에 있다. 이 변경은 repair_rmf의 테스트·문서·증거로 구성된다. [인계 및 재현](HANDOFF.md)

요약 JSON에는 Fake 상태, 검사 결과, 전후 원장·예약 상태가 들어 있다. 임의 wire/Booking 식별자와 라벨은 생략했다. 전체 JSON 9개와 pytest 결과는 로컬 `/tmp/repair-rmf-d7-d11.OY00mUfE`, 회귀 결과는 `/tmp/repair-rmf-d7-d11-regression.W5bFPPkq`에 있다. 테스트 컨테이너는 완료 후 종료됐다.
