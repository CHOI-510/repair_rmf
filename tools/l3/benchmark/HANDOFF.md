# Codex 4 인계

- 기준 repair_rmf `564c44079486e7fce3ea0822ba70bdafc59d9628`, 협동3 `aadd520012ce6c6515374e33e7d54c4603d1cc24`. 최신 refs를 별도 임시 bare 저장소에 fetch했다.
- 전용 브랜치 `agent/l3-benchmark`. 최신 변경 커밋 확인은 `git log -1 --format=%H -- tools/l3/benchmark`를 사용한다.
- 입력 정규화, 지표, 증거 분리, 비교표/SVG, PoC6 transcript 어댑터, S01과 passive collection 구현.
- 단위 테스트 11건 PASS. 원본 실행 로그에서 과거 정량 소요 시간은 복구되지 않았다.
- 로컬 ROS Jazzy/RMF에서 12개 패키지 빌드 PASS. 최초 실행에서 샌드박스 DDS 제한과 기존 런치 도메인 제한을 확인했다. Action UUID 읽기 실패는 `goal_info.goal_id.uuid`로 수정했다.
- [README](README.md)의 테스트와 S01 실행 명령으로 재개한다. 이후 공유 환경에서는 [통합 절차](INTEGRATION.md)에 따라 실제 Isaac 결과를 수집한다.
- Fake smoke 공통 조건 통과 뒤 각 3회 반복 PASS. 반복 결과와 실패 원인은 [실행 보고](REPORT.md), 실행 ID 및 시각은 [manifest](evidence/s01/manifest.json) 참조.
- 최종 단위 테스트 13건 PASS. 최초 전용 checkout 단위 실행은 모듈 import 경로로 실패했다. README대로 benchmark 폴더에서 실행해 해결했다. 로컬 최종 단위 증거는 `/tmp/l3-bench-runtime/unit-final-YJR7Muiw`, 그래프 입력은 `/tmp/l3-bench-runtime/settled-repeat`다.
- 남은 작업은 순서 무작위화 반복, L1 계측 이벤트 연결, L2 및 L3 결과 매핑, Isaac passive 토픽 검증이다. 원본 로그는 실행 PC 로컬에 있으므로 다른 컴퓨터에서는 Git의 경량 evidence를 확인하거나 새 실행으로 재생성한다.
- 커밋 이력에서 파이프라인은 `3d205d7`, Fake 실행 및 passive 수집기는 `581f196`이다. 후속 증거 커밋을 포함한 현재 SHA는 `git rev-parse HEAD`로 확인한다.

- RMF 참가자 파일을 실행별 디렉터리로 격리한 커밋은 `151617a`다. 최종 비교는 공통 DDS 안정화 단계까지 적용한 실행을 사용한다.

## 2차 개발

- 시작 커밋 `4cc869d`. 기존 S01 증거 폴더는 1차 결과이며 2차 자료와 독립적으로 사용한다. 확장 코드는 `1d76cbb`이며 최종 SHA는 `git log -1 --format=%H -- tools/l3/benchmark`에서 확인한다.
- 이전 기준 소스의 로컬 ROS Jazzy 빌드를 재사용했다. 각 smoke와 blocked preflight는 별도 실행 ID로 기록했다. 단위 테스트 17개 PASS. 설정, 원본 stdout/stderr 및 이벤트는 실행 PC의 `/tmp/l3-bench-v2`에 있다. 다른 PC에서는 Git의 요약을 사용하거나 소스 SHA를 고정해 재실행한다.
- 다음 작업은 통합 두 로봇 adapter/graph를 확보하고 S03 양쪽을 실행한 뒤, 공통 취소·정지 계약으로 S07을 연결하는 것이다. L2/L3의 독립 결과는 실제 관제 경로로 재측정한다. Isaac collector 구독은 승인된 Isaac 환경에서 점검한다.
- `cd tools/l3/benchmark && python3 -B -m unittest discover -s tests -v`. [README](README.md)의 `run_fake.py --scenario S02` 절차로 재개한다. 통합 계측과 Isaac 명령은 [INTEGRATION](INTEGRATION.md)에 있다.
- 2차 계측 실행은 S01/S02/S08 양쪽 PASS, S03 FSM PASS 및 RMF BLOCKED, S07 양쪽 BLOCKED. 최종 2차 비교 및 모든 시도 ID는 [2차 manifest](evidence/v2/manifest.json)에 있다.
- 상세 단위 실행 원본은 `/tmp/l3-bench-v2/unit-ZSixZgLY`, 빈 도메인의 passive 구독 원본은 `/tmp/l3-bench-v2/collector-gXj8YC72`에 있다.
