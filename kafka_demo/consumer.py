"""토픽에 들어간 메시지를 처음부터 읽어 반응조별 건수와 파티션을 확인한다.

    .venv/bin/python kafka_demo/consumer.py
"""
import argparse
import json
from collections import Counter, defaultdict

from kafka import KafkaConsumer


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bootstrap", default="localhost:9092")
    ap.add_argument("--topic", default="sensor.raw")
    ap.add_argument("--idle-ms", type=int, default=5000, help="이 시간 동안 새 메시지가 없으면 종료")
    args = ap.parse_args()

    consumer = KafkaConsumer(
        args.topic,
        bootstrap_servers=args.bootstrap,
        auto_offset_reset="earliest",
        enable_auto_commit=False,
        group_id=None,  # 확인용: 오프셋을 저장하지 않고 매번 처음부터
        consumer_timeout_ms=args.idle_ms,
        value_deserializer=lambda b: json.loads(b),
    )
    count = Counter()
    partitions = defaultdict(set)
    out_of_order = 0
    last_seq = {}
    first = None
    for msg in consumer:
        rec = msg.value
        rid = msg.key.decode()
        count[rid] += 1
        partitions[rid].add(msg.partition)
        if rid in last_seq and rec["seq"] <= last_seq[rid]:
            out_of_order += 1
        last_seq[rid] = rec["seq"]
        first = first or rec
    consumer.close()

    print(f"total={sum(count.values())} out_of_order={out_of_order}")
    for rid in sorted(count):
        print(f"  {rid:16s} messages={count[rid]:5d} partition={sorted(partitions[rid])}")
    if first:
        print("first message:", json.dumps({k: first[k] for k in
              ["run_id", "seq", "scale_class", "process_time_h", "temperature_c", "ph"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
