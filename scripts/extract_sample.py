"""IndPenSim 원본 CSV에서 실제 행을 꺼내 샘플 파일을 만든다.

원본 CSV(100_Batches_IndPenSim_V3.csv)의 주의점:
    헤더는 2,239칸인데 데이터 행은 2,237칸이다.
    헤더의 '1- No Raman spec', ' 1-Raman spec recorded' 두 칸(원래 한 컬럼 이름이 쉼표로 잘린 것)에
    해당하는 데이터가 없어서, 헤더 33번 이후는 데이터보다 두 칸 밀려 있다.
    -> 헤더를 그대로 쓰면 'Batch ID' 자리에 라만 값이 읽힌다.
    공정 센서 컬럼(0~32번)은 영향이 없다.

사용법:
    python scripts/extract_sample.py <CSV 경로> --batch 17 --from-hour 42 --rows 5
    python scripts/extract_sample.py <CSV 경로> --batch 95 --fault-only --rows 3
"""
import argparse
import csv
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

N_PROCESS = 33  # 0~32번: 공정 센서 컬럼 (헤더와 데이터 위치 일치)
META = ["PAT_ref", "Batch_ref", "Batch_ID", "Fault_flag"]  # 데이터 33~36번 실제 의미
IDX_BATCH_ID = 35

# 메시지 필드명 -> 데이터 컬럼 위치
FIELDS = {
    "process_time_h": 0,         # Time (h)
    "temperature_k": 17,         # Temperature(T:K)
    "ph": 16,                    # pH(pH:pH)
    "dissolved_oxygen_mg_l": 12, # Dissolved oxygen concentration(DO2:mg/L)
    "substrate_g_l": 11,         # Substrate concentration(S:g/L)
    "penicillin_g_l": 13,        # Penicillin concentration(P:g/L)
    "aeration_rate_l_h": 1,      # Aeration rate(Fg:L/h)
    "agitator_rpm": 2,           # Agitator RPM(RPM:RPM)
    "sugar_feed_rate_l_h": 3,    # Sugar feed rate(Fs:L/h)
    "fault_ref": 31,             # Fault reference(Fault_ref:Fault ref)
}


def to_num(v: str):
    v = v.strip()
    if v == "" or v.lower() == "nan":
        return None
    return float(v)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("csv_path")
    ap.add_argument("--batch", type=int, default=17)
    ap.add_argument("--from-hour", type=float, default=0.0)
    ap.add_argument("--fault-only", action="store_true", help="fault_ref=1인 행만")
    ap.add_argument("--rows", type=int, default=5)
    ap.add_argument("--out", default="samples")
    args = ap.parse_args()

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    with open(args.csv_path, encoding="utf-8", errors="replace", newline="") as f:
        reader = csv.reader(f)
        header = next(reader)
        process_header = header[:N_PROCESS]
        rows = []
        for row in reader:
            b = int(float(row[IDX_BATCH_ID]))
            if b < args.batch:
                continue
            if b > args.batch:
                break
            if float(row[0]) < args.from_hour:
                continue
            if args.fault_only and row[FIELDS["fault_ref"]] != "1":
                continue
            rows.append(row)
            if len(rows) >= args.rows:
                break

    if not rows:
        raise SystemExit("조건에 맞는 행이 없습니다.")

    suffix = "_fault" if args.fault_only else ""
    stem = f"indpensim_batch{args.batch:03d}{suffix}"

    # 1) 원본 행 (공정 센서 + 메타 컬럼, 라만 2,200칸 제외)
    raw_path = out / f"{stem}_raw.csv"
    with raw_path.open("w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(process_header + META)
        for r in rows:
            w.writerow(r[: N_PROCESS + len(META)])

    # 2) Kafka 메시지 형식 (event_time = 재생 시작 시각 + 공정 경과 시간)
    start = datetime(2026, 12, 10, 9, 0, 0, tzinfo=timezone.utc)
    msgs = []
    for r in rows:
        m = {"fermenter_id": f"F-{args.batch:03d}", "batch_id": args.batch}
        m["event_time"] = (start + timedelta(hours=float(r[0]))).strftime("%Y-%m-%dT%H:%M:%SZ")
        for k, i in FIELDS.items():
            m[k] = to_num(r[i])
        m["fault_ref"] = int(m["fault_ref"] or 0)
        msgs.append(m)

    json_path = out / f"{stem}_messages.json"
    json_path.write_text(json.dumps(msgs, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    print(f"저장: {raw_path}, {json_path}")
    print(json.dumps(msgs[0], indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
