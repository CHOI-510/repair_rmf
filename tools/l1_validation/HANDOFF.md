# L1 재개 기록

fetch 확인 기준은 repair_rmf 564c440, 협동3 feat-26-rmf-level1 aadd520.

Task A. 현재 HEAD의 TF/fleet 단위 7 PASS. Jazzy를 source한 전체 단위 수집은
rmf_adapter 누락으로 중단되어 motion 4개와 pose status 2개 미검증.
PoC 1 ROS Fake E2E 및 FSM/RMF 통합은 RMF 설치와 Docker CLI 부재로 미실행.
과거 E2E 5 PASS 및 단위 13 PASS는 세션 기록 참조.

재개: Jazzy, RMF 및 협동3 install overlay를 source한 뒤
`tools/l1_validation/verify_l1.sh unit` 및
`tools/l1_validation/verify_l1.sh poc1 --case all --evidence /tmp/l1-poc1`.
캐시 이미지가 있는 경우 `tools/l1_validation/verify_l1.sh backend <feature-checkout> /tmp/l1-backend`.

Task B. CPU TF fault 회귀 및 robot1 시계·TF·odom 관측 도구 추가. 격리 DDS의 실제 tf2 frame 및 robot1/robot2 테스트 1 PASS. Task C 관측과 JSON 요약 완료. 이동·취소 자동화와 Task D 통합 장애 검증 미완료. 재개 명령 및 조건은 README.md와 REPORT.md 참조.
