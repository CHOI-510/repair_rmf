# L2 양방향 협상 통합

- L2 기반 원격 SHA `1093abd04d063ea9f085e1fb5858becbf64a6c56`
- 독립 증명 원격 SHA `15ea5b003c6d84866940fbae072afd1d78a4bce4`
- 검증 환경 `repair-rmf:jazzy`, Docker `--network none`, ROS 도메인 152와 `LOCALHOST`. 독립 증명은 자체 실행기의 도메인 157을 사용했다.

## 구조와 적용 범위

| 구분 | 독립 증명 | 기존 L2 어댑터 |
| --- | --- | --- |
| 요청 | `EasyFullControl`로 두 `compose/go_to_place` 직접 요청을 제출 | 같은 EFC API와 RMF Schedule을 사용한다. 기존 검증은 ROS task API, 수동 충돌 주입 또는 한 대와 가상 participant의 조합을 사용했다. |
| 이동 | 각 EFC 콜백을 처리하는 루프 안에서 pose를 보간하고 도착 시 `execution.finished()` 호출 | `tools/l2/adapter.py`가 `FakeFleet`의 `MoveTo` 클라이언트를 사용한다. 별도 서버의 Action 성공, 최신 pose의 위치·방향 허용 오차, EFC 활동 유효성을 모두 확인한 뒤 활동을 완료한다. |
| 계획 교체 | stop 콜백이 루프 안의 활성 명령을 제거 | 이전 Action이 종료될 때까지 이동 슬롯을 유지한다. 같은 task의 새 활동은 terminal과 pose 안정화 확인 후 다시 게이트에 들어간다. |
| 그래프 | 중앙 병목, 우회 siding, 서로 분리된 최종 목적지를 가진 합성 그래프 | 기존 `crossing`의 목표는 반대편 로봇의 중간 지점이라 종료점 점유 조건이 다르다. 기존 차선 번호와 graph를 사용하는 회귀는 기존 시나리오로 실행했다. |

`--bidirectional` 실험 모드는 같은 L2 `Robot` 코드를 사용한다. 두 로봇이 준비되면 함께 등록하고, 시험 서비스에서 두 직접 요청을 제출한다. 독립 증명의 합성 graph와 fleet 설정을 fixture로 사용하며 이동 루프나 itinerary 주입은 가져오지 않았다.

새 MoveTo를 보내려면 참가자의 최신 Notice, 같은 라운드의 `resolved=true`와 선택 테이블 포함 여부, 해당 참가자의 `updating=true` ACK와 `ItinerarySet` revision, EFC의 현재 plan ID가 일치해야 한다. 최신 pose부터 목적지까지 유효한 구간과 출발 시각도 확인한다. Delay는 연속된 revision에만 적용하며, Set의 승인 revision은 별도로 보존한다. Clear와 delta 누락은 해당 계획의 실행을 막는다. 대기 명령은 task와 EFC 활동의 유효성을 다시 확인하고, 이미 활성·대기·전송된 활동의 중복 콜백을 무시한다. 기존 L2의 일반 모드와 기존 기본 FSM 경로는 별도 진입점을 사용한다.

초기 시도에서는 두 번째 참가자가 최초 계획부터 우회했고 명시적인 협상은 없었다. 게이트는 MoveTo를 발행하지 않았고 검증기는 시간 초과로 실패했다. DDS 기본 프로필로 바꾼 뒤에도 초기 계획에서 회피하는 실행이 있었다. 양쪽 등록 사이의 로깅을 등록 직후로 옮긴 최종 코드에서는 세 번 모두 충돌과 협상을 관측했다. 태스크 활성화 순서에 따라 충돌을 사전에 회피할 수 있으므로 양쪽 일정이 충돌하는 초기 계획과 실제 협상 메시지를 각각 검증한다. TaskManager는 직접 요청을 대기열에 넣고 배치 시작 시각과 현재 상태를 평가해 다음 태스크를 활성화한다. [Open-RMF Jazzy TaskManager](https://github.com/open-rmf/rmf_ros2/blob/2.7.2/rmf_fleet_adapter/src/rmf_fleet_adapter/TaskManager.cpp)

## 결과와 적용 범위

독립 증명 재실행은 3/3 PASS였으며 최소 중심 간격은 세 번 모두 2.2002 m였다. 제품 경로의 판정은 아래의 별도 실행 증거를 사용한다.

| 실행 | 판정 | 협상 및 주행 | 최소 중심 간격 |
| --- | --- | --- | --- |
| [1](tools/l2/evidence/bidirectional/trial-1.json) | PASS | 양쪽 승인 Set, Action 4+4 성공, 두 RMF 완료 | 2.2915 m |
| [2](tools/l2/evidence/bidirectional/trial-2.json) | PASS | 양쪽 승인 Set, Action 4+4 성공, 두 RMF 완료 | 2.2866 m |
| [3](tools/l2/evidence/bidirectional/trial-3.json) | PASS | 양쪽 승인 Set, Action 4+4 성공, 두 RMF 완료 | 2.2827 m |

세 실행 모두 최초 itinerary의 계산 간격은 약 0 m였다. 각 실행에서 두 participant의 Notice, proposal 4건, `resolved=true`, 양쪽 업데이트 ACK와 Set 일치를 확인했다. 한 로봇은 사이딩을 경유했고 다른 로봇은 중앙을 통과했다. 모든 Action의 UUID, 성공 상태와 도착 pose를 대조했고 두 RMF 작업이 `completed`였다. 각 launch의 자식 프로세스 4개는 정상 종료했다. 원본 메시지와 pose 표본은 로컬 `/tmp/l2-product-verified.Gm7eLT/trial-{1,2,3}/observations.json`에 보관한다.

- **PASS** 차선 폐쇄·재개, cancel, offline, 기존 계획 교체, 단위 테스트 9개.
- **PASS** 별도 `negotiation-active` 회귀에서 이전 Action의 CANCELED 결과, 최신 pose 안정화, 새 Action의 북쪽 우회, RMF 완료를 순서대로 확인했다. 이전 시도에서는 TimedFake가 새 itinerary를 먼저 받아 ABORTED를 반환해 task가 취소됐다. 수정 후 어댑터가 이전 Action에 stop을 요청하고 대체 경로를 넘기는 순서를 확인했다. 상대는 정지한 가상 participant였으며, 경로 철회 후 RMF 재계획을 거쳤다.
- **PARTIAL** 실제 L2 Action 경로를 사용하는 합성 CPU/Fake 통합 범위까지 검증했다. 실제 정비소 지도, Nav2, Isaac, 실기기, 일반 L2 그래프에서의 양방향 통과, 승인 모드의 연속 협상 및 진행 중 양쪽 계획 재교체는 미검증이다. 엄격 승인 모드는 선택된 Set의 증거를 요구하며, 명시적 협상 없이 재계획되면 작업을 보류한다.


## 후속 QA · 두 로봇이 움직이는 동안 재협상

기준 SHA는 원격에서 확인한 `215ae5cd6bfd3107e0c07ef10dafb76b091c944f`다. 기존 결과 및 worktree를 보존하고 후속 브랜치에서만 작업했다. 격리 Docker, CPU/Fake, 도메인 158, LOCALHOST를 사용했다.

시험은 초기 승인으로 양쪽 MoveTo를 시작하고, 두 로봇의 최신 pose가 연속 표본에서 실제로 이동했음을 확인한다. 두 Action이 모두 살아 있는 동안 fixture가 Schedule에 미래의 맞은편 transit을 넣는다. 새 conflict와 승인 플랜은 RMF Schedule 및 활성 EFC 협상기가 생성한다. fixture의 임시 itinerary는 MoveTo 승인 경로에 들어갈 수 없다.

승인 게이트는 같은 최신 Notice의 두 참가자가 모두 resolved 선택 테이블에 있고, 두 ACK가 각자의 현재 Set revision과 일치할 때 열린다. EFC 콜백에서 본 plan ID, MoveTo 직전 현재 plan ID, Schedule plan ID도 일치해야 한다. Notice를 받으면 이전 Action의 stop을 요청한다. terminal 상태가 확인되고 terminal 관측 이후 수집한 pose가 0.2초 이상 안정돼야 새 활동을 게이트에 전달한다. Fake 서버는 취소된 plan을 재사용하지 않는다.

이 graph의 안전 기준은 footprint 0.67 m와 vicinity 0.87 m로 계산한 중심 간격 1.54 m다. 실제 stamp 기준으로 정렬한 Fake pose 표본에서 양쪽 중심 간격을 구한다.

| 반복 | 새 conflict | 승인 EFC plan / Set revision (R1 · R2) | MoveTo 전송 | 최소 중심 간격 | RMF terminal |
| --- | --- | --- | --- | --- | --- |
| [1](tools/l2/evidence/moving-replan/run-1.json) | 1 · resolved | 2003/6 · 2005/6 | 5 · 5 | 2.2742 m | completed · completed |
| [2](tools/l2/evidence/moving-replan/run-2.json) | 1 · resolved | 2003/7 · 2005/6 | 5 · 5 | 2.2569 m | completed · completed |
| [3](tools/l2/evidence/moving-replan/run-3.json) | 1 · resolved | 2004/6 · 2004/6 | 5 · 5 | 2.2591 m | completed · completed |

세 실행의 graph 파일 SHA-256은 `b2fd6059ab5e82bb880e2ca3308ff43f12c35a5c1fdc962607ffa5b684ad898b`다. 각 로봇의 첫 Action은 CANCELED로 종료됐고 이후 최신 pose 표본으로 정지 상태를 확인했다. 새 계획의 Action 네 건과 최종 pose가 각 로봇에서 확인됐다. Action UUID·시각·pose stamp, 원본 Notice·ACK·Conclusion은 각 실행 JSON에 있다.

| 판정 | 사례 | 관측 |
| --- | --- | --- |
| PASS | ACK 지연 | Robot 2의 ACK 적용을 약 2.5초 지연했다. 두 어댑터 모두 적용 전 새 MoveTo 0건. 이후 두 RMF 작업 완료. 최소 2.298 m. |
| PASS | 이전 Action terminal 지연 | Robot 2는 Action 취소 수락 후 terminal을 2.5초 늦췄다. terminal과 pose 안정화 후 첫 교체 MoveTo를 전송했다. 양쪽 완료. 최소 1.996 m. |
| PASS | 주행 중 Robot 2 취소·오프라인 | 결함별 시험에서 Robot 2 재출발 0건. 남은 작업은 시험 종료 시 명시적으로 정리했다. |
| PASS | 차선 폐쇄 중 재협상 | 중앙 lane 4–7 폐쇄 후 양쪽이 사이딩을 경유하고 완료했다. 최소 3.072 m. |
| PASS | 기존 회귀 | 최초 양방향 병목 3/3, 차선 폐쇄·재개, 취소, 오프라인, 계획 교체, 한 대가 이동 중인 협상 인계. |
| PASS | 오래된 itinerary, 중복 callback, 이전 EFC plan, 미종료 Action | L2 게이트 및 디스패치 경계 단위 테스트로 차단을 확인했다. 전체 단위 테스트 15개 통과. |
| PASS | 양쪽 이동 중 실제 RMF 협상 거절 | stubborn fixture를 사용한 [1회차](tools/l2/evidence/moving-replan/reject-1.json), [2회차](tools/l2/evidence/moving-replan/reject-2.json), [3회차](tools/l2/evidence/moving-replan/reject-3.json)에서 Rejection과 `resolved=false` 및 빈 선택 테이블을 받았다. 양쪽 기존 Action이 CANCELED였고 교체 MoveTo는 0건이었다. |
| PARTIAL | 결함 주입 범위 | 오래된 itinerary 재전송과 중복 callback, 오래된 EFC plan은 L2 게이트 경계 단위 테스트 범위다. DDS에서 실제 메시지를 재전송하는 주행 시험은 미검증이다. |
| FAIL | 개발 중 일부 실행 | DDS 전달 경합으로 Fake가 취소된 계획을 먼저 읽어 교체 Action을 중단했다. 초기 오프라인 종료에서도 adapter 비정상 종료를 관측했다. 이전 plan 재사용 금지와 테스트 종료 전 작업 정리 후 최종 실행은 정상 종료했다. |
| BLOCKED | 없음 | 기존 및 후속 검증에 필요한 CPU/Fake 격리 환경을 사용할 수 있었다. |

검토한 JSON 요약은 [evidence](tools/l2/evidence/moving-replan/)에 있다. 원본 관측은 `/tmp/l2-moving-final-primary.ZU3pmc`, `/tmp/l2-moving-final-faults.gq3vWI`, `/tmp/l2-moving-final-regression.EcuOq2`, `/tmp/l2-moving-reject-final.u96ppq`, `/tmp/l2-moving-cleanup-final.YgG8bH`에 있다. 최종 실행마다 작업 전용 launch 프로세스 4개가 정상 종료했다. 현장 그래프, Nav2, Isaac, GPU, 실장비는 수행 범위 밖이다.
