"""수집한 JSONL을 Kafka 토픽으로 보내 본다 (2차시 선택 과제 — 3차시에 본격 Producer로 발전).

여러 반응조의 run을 공정 경과 시간 순으로 섞어서 보내, 동시에 돌아가는 반응조를 흉내 낸다.
key = run_id 이므로 같은 반응조 메시지는 같은 파티션에 순서대로 들어간다.

    .venv/bin/python kafka_demo/producer.py --hours 2
"""
import argparse
import heapq
import json
import time
from pathlib import Path

from kafka import KafkaProducer

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_RUNS = [
    "indpensim/PEN-B017", "indpensim/PEN-B095",
    "yeast/YST-EXP002-R01", "yeast/YST-EXP002-R02", "yeast/YST-EXP002-R03", "yeast/YST-EXP002-R04",
    "yeast/YST-EXP013-P",
]


def read_run(path: Path, max_h: float):
    with open(path, encoding="utf-8") as f:
        for line in f:
            rec = json.loads(line)
            if rec["process_time_h"] > max_h:
                return
            yield rec["process_time_h"], rec["run_id"], rec


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--bootstrap", default="localhost:9092")
    ap.add_argument("--topic", default="sensor.raw")
    ap.add_argument("--runs", nargs="*", default=DEFAULT_RUNS)
    ap.add_argument("--hours", type=float, default=2.0, help="각 run에서 보낼 공정 시간 범위 (0~H시간)")
    args = ap.parse_args()

    producer = KafkaProducer(
        bootstrap_servers=args.bootstrap,
        key_serializer=lambda k: k.encode(),
        value_serializer=lambda v: json.dumps(v, ensure_ascii=False).encode(),
        acks="all",
    )
    streams = [read_run(ROOT / "data/collected" / f"{r}.jsonl", args.hours) for r in args.runs]
    t0 = time.perf_counter()
    sent, failed = 0, 0
    futures = []
    for _, run_id, rec in heapq.merge(*streams, key=lambda x: x[0]):  # 공정 시간 순으로 섞기
        futures.append(producer.send(args.topic, key=run_id, value=rec))
    producer.flush()
    for fu in futures:
        try:
            fu.get(timeout=10)
            sent += 1
        except Exception:
            failed += 1
    producer.close()
    print(f"topic={args.topic} runs={len(args.runs)} sent={sent} failed={failed} "
          f"elapsed={time.perf_counter() - t0:.2f}s")


if __name__ == "__main__":
    main()
