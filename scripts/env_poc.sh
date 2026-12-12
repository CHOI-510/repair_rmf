#!/usr/bin/env bash
# source 전용: 독립 PoC 환경 (도메인 141, localhost, UDP loopback). 팀 도메인 136 과 분리.
_RMF_REPO="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
export ROS_DOMAIN_ID=141 ROS_AUTOMATIC_DISCOVERY_RANGE=LOCALHOST RMW_IMPLEMENTATION=rmw_fastrtps_cpp
export FASTRTPS_DEFAULT_PROFILES_FILE="$_RMF_REPO/config/fastdds_loopback.xml"
unset _RMF_REPO
