"""IndPenSim (100,000 L 페니실린 발효 시뮬레이션) 어댑터.

원본: 100_Batches_IndPenSim_V3.csv (헤더 2,239칸 / 데이터 2,237칸)
헤더 33번 이후가 데이터보다 2칸 밀려 있으므로 컬럼은 이름이 아니라 위치로 읽는다.
라만 스펙트럼(데이터 37번 이후 2,200칸)은 이번 수집 대상에서 제외한다.
"""
import csv
from pathlib import Path

from ..common import now_utc, to_float

SOURCE = "indpensim"
EXPECTED_COLS = 2237
IDX_FAULT_REF, IDX_CONTROL_REF, IDX_PAT_REF, IDX_BATCH_REF, IDX_BATCH_ID, IDX_FAULT_FLAG = 31, 32, 33, 34, 35, 36

# 데이터 위치 -> 저장 필드명 (공정 센서 0~30번)
EXTRA_COLS = {
    3: "sugar_feed_l_h",
    4: "acid_flow_l_h",
    5: "base_flow_l_h",
    6: "cooling_water_l_h",
    7: "heating_water_l_h",
    8: "water_injection_l_h",
    9: "air_head_pressure_bar",
    10: "dumped_broth_l_h",
    11: "substrate_g_l",
    13: "penicillin_g_l",
    14: "vessel_volume_l",
    15: "vessel_weight_kg",
    18: "generated_heat_kj",
    19: "co2_offgas_pct",
    20: "paa_flow_l_h",
    22: "oil_flow_l_h",
    24: "our_g_min",
    25: "o2_offgas_frac",  # 헤더는 %지만 값이 0.13~0.23 -> 비율로 해석
    28: "cer_g_h",
    29: "nh3_shots_kg",
}
# 하루 몇 번만 측정되는 오프라인 값 (98% 결측) -> 값이 있을 때만 저장
OFFLINE_COLS = {
    21: "paa_offline_g_l",
    23: "nh3_offline_g_l",
    26: "penicillin_offline_g_l",
    27: "biomass_offline_g_l",
    30: "viscosity_offline_cp",
}


def control_strategy(batch: int) -> str:
    if batch <= 30:
        return "recipe"
    if batch <= 60:
        return "operator"
    if batch <= 90:
        return "raman_apc"
    return "recipe_with_faults"


def run_id_of(batch: int) -> str:
    return f"PEN-B{batch:03d}"


def to_record(row, batch, seq, source_file):
    extras = {name: to_float(row[i]) for i, name in EXTRA_COLS.items()}
    for i, name in OFFLINE_COLS.items():
        v = to_float(row[i])
        if v is not None:
            extras[name] = v
    extras["control_strategy"] = control_strategy(batch)

    temp_k = to_float(row[17])
    return {
        "source": SOURCE,
        "run_id": run_id_of(batch),
        "seq": seq,
        "organism": "Penicillium chrysogenum",
        "product": "penicillin",
        "scale_class": "production",
        "nominal_volume_l": 100000,
        "process_time_h": to_float(row[0]),
        "temperature_c": None if temp_k is None else round(temp_k - 273.15, 4),
        "ph": to_float(row[16]),
        "do_mg_l": to_float(row[12]),
        "do_pct_air_sat": None,
        "agitation_rpm": to_float(row[2]),
        "aeration_l_h": to_float(row[1]),
        "extras": extras,
        "label": {"fault_ref": int(to_float(row[IDX_FAULT_REF]) or 0)},
        "source_file": source_file,
        "ingest_time": now_utc(),
    }


def iter_runs(csv_path: Path, skip: set):
    """(run_id, 메타, 행 생성기) 를 배치 순서대로 내보낸다.

    원본은 배치 순서로 정렬된 한 파일이므로 배치 경계에서 끊어서 내보낸다.
    skip에 있는 run은 읽기만 하고 건너뛴다.
    """
    f = open(csv_path, encoding="utf-8", errors="replace", newline="")
    reader = csv.reader(f)
    next(reader)  # 헤더 (위치 기반으로 읽으므로 사용하지 않음)
    source_file = csv_path.name

    pending = None
    buf = []
    for line_no, row in enumerate(reader, start=2):
        if len(row) != EXPECTED_COLS:
            buf.append(("bad", line_no, len(row)))
            continue
        try:
            batch = int(float(row[IDX_BATCH_ID]))
        except ValueError:
            buf.append(("bad", line_no, "batch_id"))
            continue
        if pending is not None and batch != pending:
            if run_id_of(pending) not in skip:
                yield run_id_of(pending), buf, source_file
            buf = []
        pending = batch
        if run_id_of(batch) in skip:
            continue
        buf.append(("ok", line_no, row[:IDX_FAULT_FLAG + 1], batch))
    if pending is not None and run_id_of(pending) not in skip:
        yield run_id_of(pending), buf, source_file
    f.close()


def collect_run(buf, source_file, writer):
    for seq, item in enumerate(buf):  # seq = 해당 배치 안의 원본 행 순번
        if item[0] == "bad":
            writer.fail_raw("parse:column_count_or_batch_id", {"line": item[1], "detail": item[2]})
            continue
        _, line_no, row, batch = item
        try:
            rec = to_record(row, batch, seq, source_file)
        except (ValueError, IndexError) as e:
            writer.fail_raw("parse:value", {"line": line_no, "error": str(e)})
            continue
        writer.write(rec)
