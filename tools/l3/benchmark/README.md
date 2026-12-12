# FSM/RMF Level 3 Benchmark

Python 3 표준 라이브러리로 이벤트 입력, 실행별 지표, 조건별 비교를 처리한다. ROS 의존성은 Fake 실행과 Isaac passive 수집에 한정된다.

```bash
cd tools/l3/benchmark
python3 -B -m unittest discover -s tests -v
python3 -B benchmark.py fixtures/s01.jsonl --mode fixture --out /tmp/l3-fixture-report
python3 -B benchmark.py /path/to/runs/*/events.jsonl --out /tmp/l3-measured-report
python3 -B import_history.py /path/to/console.log /tmp/poc6.jsonl --run-prefix poc6-old --source-sha unknown
python3 -B benchmark.py /tmp/poc6.jsonl --mode historical --out /tmp/l3-history-report
```

빈 출력 디렉터리를 지정한다. 기본 measured 모드는 Fake E2E와 Isaac을 별도 섹션과 파일로 분리하며 fixture/mock/historical을 제외한다. 같은 환경에서도 시나리오, 조건, 로봇 수, 코드 SHA, 시계가 일치해야 비교된다. `metrics.json`은 개별 실행 통계와 진단을, `comparison.csv`는 비교 평균·편차·변화량을 담는다. SVG의 가로 막대는 같은 지표의 두 backend에 공통 축을 적용한다.

## Fake S01

아래 명령은 repair_rmf 저장소 루트에서 실행한다.

기준 소스의 별도 스냅샷을 준비하고 ROS Jazzy/RMF 설치 후 빌드한다. `RMF_SOURCE`, `COOP_SOURCE`, `RUN_DIR`은 절대 경로를 사용한다. 기존 워크스페이스의 build/install/log 및 팀 서비스와 분리한다.

```bash
source /opt/ros/jazzy/setup.bash
CMAKE_BUILD_PARALLEL_LEVEL=2 colcon --log-base "$RUN_DIR/log" build \
  --base-paths "$COOP_SOURCE" "$RMF_SOURCE" --build-base "$RUN_DIR/build" \
  --install-base "$RUN_DIR/install" --executor sequential
source "$RUN_DIR/install/local_setup.bash"
python3 -B tools/l3/benchmark/run_fake.py --scenario S01 --backend both --repeat 1 \
  --rmf "$RMF_SOURCE" --coop "$COOP_SOURCE" --source-sha "$RMF_SHA+$COOP_SHA" \
  --out "$RUN_DIR/fake"
```

정상 실행이 확인되면 새 결과 폴더에서 `--repeat 3`으로 실행한다. S01은 ROS 도메인 154와 localhost Fast DDS로 한 대를 구동하고 실행별 DB·로그를 보존한다. 설치 환경이 필요한 노드 또는 Python 의존성을 제공해야 한다. 다른 DDS 참여자가 있으면 실행을 중지한다. 드라이버 대신 Fake MoveTo를 사용하는 구체적 조건은 [시나리오](SCENARIOS.md)를 참조한다.

[스키마](DATA_SCHEMA.md) · [지표](METRICS.md) · [통합과 Isaac 명령](INTEGRATION.md) · [실행 보고](REPORT.md) · [인계](HANDOFF.md)

## 2차 실행과 최종 측정

위 S01 명령의 `--scenario`에 S02, S03, S07, S08을 각각 대입한다. 전제 불충족은 실행별 metadata에 BLOCKED로 남긴다. S04–S06 및 S09–S11도 통합 선행 조건을 보고하는 사전 점검으로 호출할 수 있다.

최종 측정 전에 검증된 양쪽 SHA 및 빌드, 동일 graph/map/fleet/이동 모델, 동일 시나리오를 확인한다. 전용 노트북의 부하가 안정되고 다른 고부하 작업이 없는 창에서 `--stage final --backend both --repeat 4`처럼 짝수 회차를 사용한다. 순서는 FSM→RMF, RMF→FSM을 번갈아 적용한다. 실행마다 schedule과 DB, Fake 초기 상태가 새로 만들어지며 실행 앞뒤 load average와 가용 RAM을 기록한다. 추후 보고서에는 반복 수, 실패·timeout 수, 평균, 중앙값, 표준편차, 범위 및 성공률을 함께 사용한다. 일반 실행의 기본값은 preliminary다. S01 초기 자료와 2차 프로토콜의 결과는 각각 별도 조건 ID를 사용한다.
