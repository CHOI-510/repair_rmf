# 협동3과 repair_rmf 구성도

기준 SHA `05e801325d3e02562be722f796016af7d7338b03`. 현재 동작과 제안 동작의 세부 근거는 [기술 보고서](REPORT.md)에 있다.

## 1. 현재 AS-IS

~~~mermaid
flowchart LR
  UI["Qt GUI / 협동3 Web"] --> N["ControlNode"]
  N --> A["Allocator / ScenarioRunner / TaskManager"]
  N --> E["EquipmentManager"]
  N --> DB["SQLite 재고 / 작업 / 이벤트"]
  A --> R["ReservationBackend / Reservations"]
  R --> M["RobotHandle / MoveToServer"]
  M --> NAV["Nav2 + EKF + AMCL"]
  A --> V["Detect 서비스"]
  A --> P["PickPlace 서버"]
  E --> R
  E --> EQ["장비 Action 서버"]
  NAV <--> I["Isaac Sim ROS Bridge"]
  P <--> I
  EQ <--> I
  NAV --> MON["StatusMonitor"]
  E --> MON
  MON --> UI
~~~

## 2. RMF 적용 TO-BE

~~~mermaid
flowchart LR
  FSM["기존 Allocator / FSM / DB"] --> MODE{"기동 시 이동 백엔드"}
  MODE -->|기본| RB["ReservationBackend"]
  MODE -->|옵션| RM["RmfBackend"]
  E["EquipmentManager"] <--> GUARD["관제 Reservations + 구간 통과 권한"]
  RM <--> GUARD
  RB --> GUARD
  RB --> MOV["로봇 MoveTo"]
  RM --> API["지정 로봇 Task 요청 / 취소"]
  RM <--> TRACK["작업 상태 추적 / 안전한 gate"]
  API --> RMF["RMF Schedule / Fleet Adapter"]
  RMF --> TRACK
  GUARD --> TRACK
  TRACK --> RMF
  RMF --> MOV
  MOV --> NAV["Nav2 / Isaac"]
  NAV -->|AMCL| RMF
  FSM --> OTHER["Detect / PickPlace / GUI / DB"]
~~~

모드 전환은 정지·예약 정합과 이전 writer 종료를 확인한 뒤 기동 시 수행한다.

## 3. ReservationBackend 현재 이동

~~~mermaid
sequenceDiagram
  participant F as Scenario worker
  participant R as reservations.go
  participant L as Reservations
  participant H as RobotHandle
  participant M as MoveTo
  F->>R: go(robot, loc, check)
  loop 목적지 획득까지
    R->>F: check()
    R->>L: try_acquire(loc, robot.id)
    alt 목적지 예약 성공
      R->>L: release_all(keep=loc)
      R->>H: move_to(loc)
      H->>M: x, y, yaw
      M-->>H: terminal + success
      H-->>R: 성공이면 location 갱신
    else 점유 또는 잠금
      opt 구역 밖 대기 지점과 조건 충족
        R->>L: try_acquire(wait)
        R->>L: release_all(keep=wait)
        R->>H: move_to(wait)
      end
      R->>R: WAITING / polling
    end
  end
  R-->>F: bool 또는 check 예외
~~~

## 4. RmfBackend 제안 이동

~~~mermaid
sequenceDiagram
  participant F as Scenario worker
  participant B as RmfBackend
  participant G as 관제 예약과 구간 gate
  participant T as RMF task API 및 상태
  participant A as Fleet Adapter
  F->>B: go(robot, loc, check)
  B->>G: 현재 상태·목적지·허용 구간 확인
  alt 잠김 또는 경로 보장 불가
    B->>B: 안전한 자리에 대기 / 제한시간 후 실패
  else 허용
    G-->>B: 예약과 epoch
    B->>T: robot_task_request
    T-->>B: request ID 응답 + booking ID
    T->>A: Navigate 활동
    A->>G: 구간 권한 확인
    T-->>B: task terminal / assigned_to
    A-->>B: 동일 epoch의 실제 이동 결과
    alt 성공 및 실제 도착
      B->>G: 도착 확정 / 목적지 보유
      B-->>F: location 갱신, True
    else 실패, 취소, 통신 단절
      B->>T: 필요 시 cancel_task_request
      B->>G: 정지 검증까지 권한·예약 보유
      B-->>F: False 또는 기존 취소 예외
    end
  end
~~~

## 5. Fleet Adapter Navigate

~~~mermaid
sequenceDiagram
  participant E as Easy Full Control
  participant A as repair_rmf Adapter
  participant M as MoveToServer
  participant N as Nav2
  participant P as AMCL / TF
  E->>A: navigate(Destination, CommandExecution)
  A->>A: map / 속도 정책 / 구간 / epoch / writer 검증
  A->>M: send_goal_async(x, y, yaw)
  M->>N: NavigateToPose
  loop 실행 중
    P-->>A: fresh map pose
    A->>E: update(RobotState, activity ID)
  end
  N-->>M: 접근 결과
  M->>M: 정차 보정
  M-->>A: terminal status + success
  alt 현재 명령 성공, 검증된 위치
    A->>E: execution.finished()
  else 실패 또는 위치 불확실
    A->>E: 제한된 replan / issue / task 취소
  end
~~~

## 6. 차량·지게차 동선 잠금

~~~mermaid
sequenceDiagram
  participant UI as 장비 명령
  participant E as EquipmentManager
  participant R as Reservations
  participant G as 신규 통과 권한
  participant X as 장비 Action
  UI->>E: enter / exit / pick / place / home
  E->>E: _blocked와 route_zones
  E->>R: lock_zones(구역, 장비, 로봇)
  Note over R,G: 현재는 목적지 예약, 마지막 장소, rect 중심점 확인
  opt RMF 적용 시 같은 예약 권한 소유자
    R->>G: 잠금 구역과 상충하는 이동 권한 확인
  end
  alt 점유, 이동 권한, 알 수 없는 위치
    R-->>E: 사유와 거절
    E-->>UI: 명령 미발행
  else 허용
    R-->>E: 구역 잠금
    E->>X: equipment_task
    X-->>E: 결과 또는 오류
    E->>R: 현재 코드는 worker 결과 뒤 unlock
    Note over E,G: RMF 운용은 정지·구역 불확실 시 해당 통과 차단 유지
  end
~~~

## 7. 작업 취소와 비상정지

~~~mermaid
sequenceDiagram
  participant U as 작업자 UI
  participant C as ControlNode
  participant B as RmfBackend
  participant A as Fleet Adapter
  participant N as MoveTo / Nav2
  participant G as 예약과 정지 확인
  U->>C: /work/cancel 또는 /control/estop
  C->>C: 기존 cancel_event 또는 ESTOP 로봇/장비 처리
  C->>B: RMF 모드 공통 취소 gate
  B->>A: 명령 epoch 격리 및 Stop, RMF task cancel 병행
  A->>N: 활성 MoveTo cancel
  N-->>A: cancel 접수 응답
  N-->>A: MoveTo 및 하위 Nav2 terminal 관측
  A->>G: fresh TF/odom으로 실제 정지 확인
  alt 정지 확인 및 구역 이탈
    G-->>B: 해당 권한 해제 가능
  else 불명 또는 연결 해제
    G-->>B: 신규 이동 차단 / 점유 유지
  end
  B-->>C: 실패 또는 기존 취소 예외
~~~

## 8. ROS 2 연결

~~~mermaid
flowchart TD
  U["GUI / 협동3 Web"] -->|"/work/request, /work/done, /work/cancel"| C["control_node"]
  U -->|"/robot/summon, /control/estop, /equipment/command"| C
  C -->|"/control/status · SystemStatus"| U
  C -->|"/vision/detect · Detect"| V["Detect"]
  C -->|"/robotN/pick_place · PickPlace"| P["팔 서버"]
  P <-->|"/robotN/arm_cmd, arm_result"| I["Isaac Bridge"]
  C -->|"/장비/equipment_task · EquipmentTask"| EQ["장비 서버"]
  EQ <-->|"장비 명령과 결과 String"| I
  C -->|"예약 모드 /robotN/move_to"| M["move_to_server"]
  C <-->|"RMF 모드 task_api_requests / task_api_responses"| F["RMF Adapter / Schedule"]
  F -->|"RMF 모드 /robotN/move_to"| M
  M -->|"/robotN/navigate_to_pose"| N["Nav2"]
  N <-->|"/robotN/scan, odom, cmd_vel"| I
  N -->|"/robotN/amcl_pose"| C
  N -->|"/robotN/amcl_pose"| F
  I -->|"/clock 단일·로봇별 tf / tf_static"| N
  I -->|"/clock"| F
  F <-->|"선택 server_uri / Web API"| W["RMF Web"]
~~~

## 9. PC A/B/C 실행

~~~mermaid
flowchart LR
  subgraph PA["PC A · GPU"]
    IA["Isaac 내장 Jazzy Fast DDS"]
    A["pc_a: Nav2/EKF/AMCL, 주행·팔 서버, 장비 서버"]
    RA["repair_rmf adapter 후보 배치"]
    IA <--> A
    A <--> RA
  end
  subgraph PB["PC B · 관제"]
    B["pc_b: ControlNode, SQLite, GUI/웹 선택"]
    T["선택형 RMF task client"]
    B <--> T
  end
  subgraph PC["PC C · 비전"]
    D["pc_c: Detect"]
  end
  PA <-->|"유선 Fast DDS, domain 136"| PB
  PB <-->|"Detect 서비스, domain 136"| PC
  RA <-->|"Schedule은 한 인스턴스"| S["RMF Schedule · 위치는 네트워크 검증 후 확정"]
~~~
