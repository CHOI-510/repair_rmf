# RMF Level 1 재개 기록

2026-12-12. 사용자 요청에 따라 리프트 연동 테스트가 진행되는 동안 RMF 작업을 보류한다. 사용자가 RMF 작업 시작을 요청하면 PoC 2부터 이어간다. 보류 중에는 Isaac, ROS 및 컨테이너를 새로 실행하지 않는다.

## 기준

- 협동3 로컬 main 및 fetch 당시 origin/main은 05e801325d3e02562be722f796016af7d7338b03으로 일치했고 작업 트리는 clean이었다. PR #19가 포함되어 있다.
- 별도 개발 저장소는 ~/repair_rmf_ws/src/repair_rmf이며, 검증 완료한 PoC 1의 로컬 커밋은 0470997이다. 실제 RMF E2E 5개와 단위 테스트 4개가 통과했다. [기존 검증 로그](../evidence/poc1/console.log)
- 협동3 소스, 공식 Demo 및 팀 워크스페이스는 수정하지 않았다. Push, 원격 repair_rmf 저장소 생성, 협동3 feature 브랜치와 PR 생성은 아직 진행하지 않았다.

## PoC 2 관측

| 시도 | 실제 관측 |
|---|---|
| 원본 4대 복제 장면, Nav2 robot1·2 | Isaac ROS 2 Bridge가 내부 Jazzy rclpy를 로드했다. 장면 복제 및 초기화 중 malloc 오류로 Isaac이 크래시했다. 유효 AMCL pose는 확보하지 못했다. |
| 임시 복제본에서 robot1만 실행, 장비 비활성, 기존 원본 USD 사용 | Isaac headless 장면과 robot1 브리지가 올라왔다. 도메인 141에서 /clock 메시지 하나를 직접 수신했고 scan/odom/TF 토픽 이름을 관찰했다. Fast DDS 공유 메모리 포트 잠금 오류 및 EKF clock 대기를 관찰했다. 유효한 /robot1/amcl_pose와 지속적인 clock 진행은 검증하지 못했다. |
| robot1 및 localhost UDP 전용 프로파일 | 공용 설정 변경 없이 시험 프로세스에만 UDP 프로파일을 사용했다. 리프트 테스트 시작 요청을 받아 세션을 종료했다. UDP 우회와 AMCL 발행 효력은 미판정이다. |

위 세션에서 만든 프로세스는 모두 종료된 것을 확인했다. 저장소 밖 임시 소스와 런타임 경로는 /tmp/repair-rmf-level1.56BXz82I였다. 주요 Nav2·Isaac 로그와 UDP 설정을 [별도 개발 저장소의 로컬 증거 디렉터리](../evidence/level1-paused/)에 복사했다. 로그는 Git 기본 제외 대상이며, 분석·구성도·회귀 기준은 [기존 문서](analysis/REPORT.md)를 재사용한다.

## 사용자 재개 요청 이후

1. 새로 실행하기 전에 리프트·Isaac 활동, 도메인 141의 DDS 노드 및 /clock, 최신 origin/main을 확인한다. 기준 136의 팀 통합 프로파일과 별도 141 프로파일은 분리한다.
2. 기존 임시 단일 robot1 구성과 localhost UDP 프로파일로 /clock 연속 표본, scan/odom/TF, lifecycle 및 /robot1/amcl_pose의 frame/timestamp/QoS를 확인한다. 검증된 map pose로 RMF를 관측 전용 등록하고 pose stale 및 연결 해제를 확인한다. 실제 이동 요청은 여기서 발행하지 않는다.
3. PoC 2 통과 후 검증된 구간으로 PoC 3을 진행한다. PoC 4에서 robot2 및 경로 안전성을 확인하고, 최소 그래프 실측은 PoC 5에서 완료한다. PoC 6에서만 협동3 feature 브랜치에 fsm/rmf 인자와 PR #19 인터락을 포함한 백엔드를 연결한다. 앞 단계가 막혀 있으면 미검증 이동은 활성화하지 않는다.
