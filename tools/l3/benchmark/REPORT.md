# Level 3 Benchmark 실행 보고

기준 SHA와 재현 명령은 [인계](HANDOFF.md)와 [README](README.md)에 있다. 정량 평가 도구는 Python 표준 라이브러리 기반이다. Fake 실행은 노트북의 호스트 ROS Jazzy와 Open-RMF 패키지를 사용한다.

과거 PoC 6의 Fake 소환·복귀·비상정지·재개와 PoC 2의 Isaac 자세 관측은 [기능 평가](ASSESSMENT.md)에 포함한다. 이전 기록에 S01과 대응하는 소요 시간 표본은 없었다. S01은 요청→목적지 조건, Action 성공 및 backend terminal 관측까지의 monotonic wall time을 측정한다.
