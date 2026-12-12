# repair_rmf

협동3의 기존 ROS 2 MoveTo를 Open-RMF Easy Full Control에 연결하는 별도 ROS 2 Jazzy 워크스페이스다. 현재 범위는 robot1 Fake MoveTo와 합성 시험 그래프다. 협동3 관제의 move_backend:=rmf 연동(브랜치 feat-26-rmf-level1)은 `./scripts/verify_control_backend.sh <협동3 checkout> <결과 디렉터리>`로 검증한다. 위치 소스는 기본 amcl(Fake)이며 Isaac · 실 AMCL 은 pose_source:=tf 를 쓴다(Isaac 은 관측만 검증, [tools/observe](tools/observe)). 상태와 다른 PC 재현은 [인계 문서](docs/LEVEL1_HANDOFF.md)를 본다. 기존 관제, reservations 및 인터페이스의 기준은 협동3 main 05e801325d3e02562be722f796016af7d7338b03이다.

## 설치 및 실행

기존 협동3 기준 checkout의 빌드 결과를 읽기 전용 underlay로 사용하고, Jazzy RMF 런타임 및 테스트용 uvicorn/wsproto가 있는 독립 환경에서 실행한다. 기존 통합용 install이 같은 SHA인지 확인한다. 이 프로젝트는 host APT, Isaac 및 CUDA 설치를 변경하지 않는다.

~~~bash
source /opt/ros/jazzy/setup.bash
source /path/to/isolated-repair-build/install/local_setup.bash
cd ~/repair_rmf_ws
colcon build --packages-select repair_rmf
source install/local_setup.bash
./src/repair_rmf/scripts/verify_poc1.sh --evidence "$PWD/evidence/poc1"
~~~

이 검증 스크립트는 도메인 141, localhost, Fast DDS, wall time을 사용한다. 실행 전 기존 동일 도메인 세션과 Demo를 확인한다. 기본 테스트는 실제 RMF Traffic Schedule, EFC 어댑터, 기존 Fake MoveTo 서버를 실행한다. loopback WebSocket 수집기는 RMF 작업 결과를 관측하며 작업을 대신 실행하지 않는다. 시나리오 선택에는 `--case success`, `cancel`, `failure`, `timeout`, `stale`를 사용한다.

수동 확인은 동일한 분리 셸에서 `export ROS_DOMAIN_ID=141 ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST RMW_IMPLEMENTATION=rmw_fastrtps_cpp`로 설정한 뒤 `ros2 launch repair_rmf poc1.launch.py`를 실행한다. 공식 도구가 설치된 경우 별도 동일 환경 터미널에서 `ros2 run rmf_demos_tasks dispatch_go_to_place -F repair -R robot1 -p test_goal` 및 `ros2 run rmf_demos_tasks cancel_task --task_id <ID>`를 사용한다. 자동 검증과 수동 launch를 동시에 실행하지 않는다.

## 문서

- [진행 상태와 다음 단계](docs/NEXT_STEPS.md)
- [협동3 분석 및 설계](docs/analysis/REPORT.md)
- [시스템과 시퀀스 구성도](docs/analysis/DIAGRAMS.md)
- [PoC 1~7 및 회귀 테스트 계획](docs/analysis/POC_PLAN.md)
- 공식 Demo Phase 2 검증 보고서(docs/evidence/REPORT.md)는 Git 제외 · 작성한 PC 에만 있음
