#!/usr/bin/env bash
# 토픽 생성 (브로커 1대라 복제 수 1). 이미 있으면 건너뜀.
set -euo pipefail
k() { docker exec -i fermenter-kafka /opt/kafka/bin/kafka-topics.sh --bootstrap-server localhost:9092 "$@"; }
k --create --if-not-exists --topic sensor.raw --partitions 6 --replication-factor 1
k --describe --topic sensor.raw
