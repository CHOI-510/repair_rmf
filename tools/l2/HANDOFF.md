# 재개 기록

기준 SHA와 결과는 REPORT.md에 있다. 전용 브랜치 `agent/l2-traffic`을 fetch 후 체크아웃한다. README 명령으로 격리 컨테이너에서 disjoint 시나리오를 먼저 실행한다. 실제 RMF 등록, 지정 Task 상태와 MoveTo UUID, pose, 종료를 확인한다. 결과 JSON은 검증기 통과 시에만 생성되며 현재 실측 예시는 없다.

남은 우선순위는 participant와 Schedule 관측, 경로를 검증한 다중 구간 executor 및 충돌 시나리오, cancel/offline 분리, 구역-차선 잠금 도구, 근거 기반 YIELDING, 실제 지도 정적 검사다. `docs/NEXT_STEPS.md`의 기록 규칙은 이번 작업의 `tools/l2/` 수정 범위에 맞춰 이 문서와 REPORT.md에 반영했다.

`lanes.py`와 합성 graph의 `config/zones.yaml`을 추가했다. `PYTHONPATH=tools/l2 python3 -B -m unittest discover -s tools/l2/tests`로 정책 테스트를 실행한다. 실제 FleetUpdateHandle 소유 프로세스에서 API 바인딩과 이벤트 연결을 확인하고, 예약 및 pose를 검증하는 같은 직렬화 경계 안에서 정책을 호출하는 작업이 남았다.

정적 지도 검사에서 waypoint 18개 모두 통과했다. README의 지도 검사 명령을 재사용하고 실측한 링크를 확보하면 `--lanes`로 입력한다. Level 3 예시 레코드는 `fixtures/disjoint.example.json`에 있다.

## 실제 RMF 재검증 이후

기존 이미지 재사용으로 두 participant, 동시 독립 이동, 차선 폐쇄·재개 경로, 취소와 offline 영향 분리를 확인했다. 현재 판정은 PARTIAL이다. 반대 방향 병목의 Fake pose가 겹쳤고 협상 메시지는 수집되지 않았다. README의 `--scenario crossing`으로 재현한다. Task 완료와 통로 간격을 별도로 판정한다.

재개 시 Schedule itinerary와 협상 토픽 연결을 먼저 계측하고, 각 Fake MoveTo 구간이 RMF가 허가한 시간·공간 범위 안에 있는지 대조한다. 협상 원인으로 인한 로봇별 대기 및 재개 근거를 확보한 뒤 YIELDING으로 연결한다. 실제 장비 연결 전 예약·pose·terminal 검증을 차선 변경 경계에 통합해야 한다.

## 3차 이후

도메인 152에서 README의 `junction --timed`를 우선 재현한다. 최종 3/3 성공이며 native RMF dependency 대기·해제와 중심 간격을 확인했다. 기존 `crossing --timed`는 3/3 footprint 실패를 재현한다. 두 경우 모두 명시적 협상 메시지는 수집되지 않았다.

남은 핵심 작업은 서로의 중간점에 도착하는 병목의 종점 점유 모델, 교통 Schedule 업데이트와 실제 동작의 온라인 대조, 협동3 YIELDING 이벤트 계약 구현이다. 장비 인터락 시나리오와 정비소 실측 lane 검증은 별도 단계다.

## 최종 독립 검증 이후

`negotiation`은 정지한 두 participant에 겹치는 계획만 주입한다. Notice와 Conclusion을 얻었으며 Conclusion은 `resolved=false`였다. `junction --timed`는 따로 RMF 초기 계획 dependency가 실행되는 회귀 시나리오다. `guarded-bottleneck --timed`는 clearance가 부족한 실제 진입을 보류·거절하며 나머지 작업은 검증기가 명시적으로 취소한다. `plan-replaced --timed`는 구 Action 중단과 다른 로봇의 완료를 검증한다.

남은 검증은 실제 움직임을 포함한 협상 해소, 검증된 별도 대기·종료점으로 병목 통과 후 정상 복구, 장비 Reservation과 zone 승인 연결이다. 원본 로그와 증거는 로컬 runtime에 보존하며 Git에는 넣지 않는다.

## Gemini 대조 이후

네트워크가 격리된 기존 Jazzy L2 컨테이너에서 ROS domain 152와 README의 overlay 환경을 사용한다. 실행마다 새 로컬 증거 경로를 지정한다.

```bash
python3 tools/l2/verify.py --scenario negotiation --evidence "$(mktemp -d /tmp/l2-idle.XXXXXX)"
python3 tools/l2/verify.py --scenario negotiation-active --evidence "$(mktemp -d /tmp/l2-active.XXXXXX)"
python3 tools/l2/verify.py --scenario junction --timed --evidence "$(mktemp -d /tmp/l2-junction.XXXXXX)"
python3 tools/l2/verify.py --scenario guarded-bottleneck --timed --evidence "$(mktemp -d /tmp/l2-guard.XXXXXX)"
```

`negotiation`은 유휴·고정 경로 간 resolved=false를 예상한다. `negotiation-active`는 활성 robot2와 가상 역방향 itinerary 간 resolved=true, 양쪽 ACK, 실제 itinerary revision, 이전 Action 종결 후 북쪽 우회 및 목표 완료를 검사한다. 로봇 하나만 주행한다. 실행별 `negotiation_rounds`는 참가자별 응답과 ACK가 가리키는 plan을 연결한다.

다음 단계는 독립 출구·대기 위치에서 양쪽에 실제 GoToPlace를 부여하고 각 참가자의 checkpoint 진행과 물리적 구역 점유를 검증하는 것이다. 보호 정책과 예약 조건을 그대로 유지한다.

## 세션 종료 인계

검증 기준 `1370603`. 종료 점검에서 자체 L2 런타임 컨테이너와 진행 중인 테스트가 없었다. 단위 테스트 8개 및 통합 검증 결과를 보존했고 문서 변경에 대해 `git diff --check`를 수행했다.

위 명령에 더해 기존 회귀를 재현하려면 같은 격리 컨테이너에서 다음을 실행한다.

```bash
for scenario in lane-closed lane-reopen cancel offline; do
  python3 tools/l2/verify.py --scenario "$scenario" --evidence "$(mktemp -d /tmp/l2-replay.XXXXXX)" || break
done
```

후속 검증은 두 실제 Fake 작업이 각각 안전한 출구를 향하도록 구성하고 협상 ACK·ItinerarySet, checkpoint 진행, 실제 pose, Action 및 RMF terminal을 양쪽에서 대조하는 것이다. 실제 장비 예약과 구역 승인의 연동도 미검증이다.
