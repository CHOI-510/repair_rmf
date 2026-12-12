# Fake 통합 재현용 Jazzy + Open-RMF. 호스트 APT 는 바꾸지 않는다.
# 검증 당시 버전: rmf_fleet_adapter 2.7.2 · rmf_traffic 3.3.3 · rmf_task 2.5.1 · uvicorn 0.27.1
FROM osrf/ros:jazzy-desktop
RUN apt-get update && apt-get install -y --no-install-recommends \
    ros-jazzy-rmf-fleet-adapter ros-jazzy-rmf-fleet-adapter-python ros-jazzy-rmf-traffic-ros2 \
    ros-jazzy-rmf-task-ros2 python3-uvicorn python3-wsproto python3-numpy python3-pytest \
  && rm -rf /var/lib/apt/lists/*
