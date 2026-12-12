# GPU 노트북 L1 선행조건

**실제 주행 BLOCKED.** 새 CLI와 기록 형식은 [GPU 인계](GPU_HANDOFF.md)를 따른다. 다음 항목의 증거를 남긴다. 현재 데스크탑 결과는 CPU/Fake 및 소스 검토 범위다.

- 실행 직전 [보고서](DESKTOP_L1_REPORT.md)의 세 원격 SHA를 다시 조회한다. 바뀐 SHA는 해당 소스로 빌드와 회귀 검증을 재실행한다. 별도 runtime을 준비하고 ROS Jazzy, Isaac 설치 경로와 실행 파일, GPU 드라이버 및 ROS bridge, Nav2 bringup, robot_localization, Open-RMF, Python YAML/Pillow를 확인한다. 이번 작업에서 GPU 환경은 검증하지 않았다.
- 전용 runtime에 고정 협동3 SHA를 `prepare_isaac_robot1.sh`로 풀고 동일 SHA로 빌드한다. runtime, install, 로그에 절대 경로를 사용하고 각 터미널에 같은 환경을 적용한다. robot1 단독, 실제 장비 제외, 같은 호스트의 도메인 141/LOCALHOST/Fast DDS loopback을 사용한다. 별도 호스트 PC B는 별도 통신 검증이 필요하다.
- 관측에서 단일 `/clock` publisher와 전진하는 stamp를 확인한다. Nav2, EKF, MoveTo, RMF schedule·adapter의 sim-time 설정을 대조한다. adapter `use_sim_time:=true`에는 `pose_source:=tf`가 필요하다.
- `/robot1/tf` 및 `tf_static`, `map → odom → base_link`, fresh filtered odom과 속도, map AMCL pose와 covariance, scan/map 정합, 초기 자세를 확인한다. 실제 lifecycle 목록을 기록하고 map_server, amcl, controller_server, planner_server, bt_navigator, velocity_smoother, collision_monitor 및 실제로 기동된 추가 서버의 active 상태를 확인한다. MoveTo와 NavigateToPose 서버 발견을 별도로 기록한다.
- `charge_A`는 기존 robot1 장면 시작점의 계측과 일치한 기록이 있다. 기존 설정은 map `(-15.5, -7.7)` m, yaw `1.570796` rad이며 이번에는 shop PGM에서 자유 셀만 재확인했다. 노트북에서 독립 landmark를 사용해 scene-to-map 변환과 실제 시작 pose를 다시 맞춘다.
- `charge_B`는 고정 설정에서 Robot2 충전 위치 레이아웃 및 Fake 시나리오에 쓰인다. 이번 검증에서 robot1이 접근할 독립 map-frame 실측 pose와 경로 근거를 확보하지 못했다. Fake `test_goal`과의 매핑은 실측 근거로 사용할 수 없다.
- 두 번째 독립 waypoint의 world/map pose, yaw, 측정 출처를 확보한다. landmark 변환의 잔차, 양방향 route, footprint·costmap·장비 구역을 검토한다. 승인된 graph, fleet YAML, controller location/waypoint의 이름과 좌표, footprint, timeout 설정을 대조한다.
- observe-only 상태에서 Fleet online, 활성 RMF task·MoveTo goal 부재, 단일 dispatch owner와 task-state relay를 별도로 확인한다. 관측 preflight와 별도로 fleet/task/owner 게이트를 확인한다.
- 향후 승인된 이동·취소 검증에는 booking/activity/goal UUID 연결, Action terminal/result, 실제 위치 변화·도착 또는 fresh TF/odom 정지, RMF terminal, 후속 goal 부재 및 예약 근거가 필요하다. `/robot/summon`에는 동일 booking을 취소할 task-ID 경로가 없어 별도 승인된 취소 경로가 필요하다. 재시작은 정지와 terminal 확인 후 검증한다.
