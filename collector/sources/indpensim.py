"""IndPenSim (100,000 L 페니실린 발효 시뮬레이션) 어댑터.

원본: 100_Batches_IndPenSim_V3.csv (헤더 2,239칸 / 데이터 2,237칸)
- 헤더 33번 이후가 데이터보다 2칸 밀려 있으므로 컬럼은 이름이 아니라 위치로 읽는다.
- 라만 스펙트럼(데이터 37번 이후 2,200칸)은 수집 대상이 아니다.
  데이터 행에 따옴표가 없으므로(전수 확인) CSV 파서로 2,237칸을 다 나누지 않고
  앞 37칸만 잘라 읽는다. 컬럼 수 검증은 쉼표 개수로 한다.
"""
from pathlib import Path

from ..common import Run, RunMeta, make_record, to_float

SOURCE = "indpensim"
EXPECTED_COLS = 2237
N_HEAD = 37  # 사용하는 앞쪽 칸 수 (0~36번)
IDX_FAULT_REF, IDX_BATCH_ID = 31, 35

# 데이터 위치 -> 저장 필드명 (공정 센서)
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


def _make_run(batch: int, rows: list, source_file: str) -> Run:
    meta = RunMeta(SOURCE, run_id_of(batch), "Penicillium chrysogenum", "penicillin",
                   "production", 100000, source_file)
    base = meta.base()
    strategy = control_strategy(batch)

    def to_record(h: list, seq: int) -> dict:
        extras = {name: to_float(h[i]) for i, name in EXTRA_COLS.items()}
        for i, name in OFFLINE_COLS.items():
            v = to_float(h[i])
            if v is not None:
                extras[name] = v
        extras["control_strategy"] = strategy
        temp_k = to_float(h[17])
        return make_record(
            base, seq,
            process_time_h=to_float(h[0]),
            temperature_c=None if temp_k is None else round(temp_k - 273.15, 4),
            ph=to_float(h[16]),
            do_mg_l=to_float(h[12]),
            agitation_rpm=to_float(h[2]),
            aeration_l_h=to_float(h[1]),
            extras=extras,
            fault_ref=int(to_float(h[IDX_FAULT_REF]) or 0),
        )

    return Run(meta, lambda: (rows, to_record))


def iter_runs(csv_path: Path, skip: set):
    """배치 순서로 정렬된 한 파일을 배치 경계에서 끊어 run으로 내보낸다.

    배치 번호를 읽지 못한 행은 직전 배치에 실패 행으로 붙인다.
    seq = 배치 안에서의 원본 행 순번 (실패 행 포함).
    """
    source_file = csv_path.name
    batch, skipping, rows = None, False, []
    with open(csv_path, encoding="utf-8", errors="replace", newline="") as f:
        next(f)  # 헤더 (위치 기반으로 읽으므로 사용하지 않음)
        for line_no, line in enumerate(f, start=2):
            if not line.strip():
                continue
            if line.count(",") != EXPECTED_COLS - 1:
                item = "parse:column_count"
            else:
                head = line.split(",", N_HEAD)[:N_HEAD]
                try:
                    b = int(float(head[IDX_BATCH_ID]))
                except ValueError:
                    item = "parse:batch_id"
                else:
                    item = head
                    if b != batch:  # 배치 경계
                        if batch is not None:
                            if not skipping:
                                yield _make_run(batch, rows, source_file)
                            rows = []  # 첫 배치 전의 실패 행은 첫 배치에 붙인다
                        batch, skipping = b, run_id_of(b) in skip
            if not skipping:
                rows.append((line_no, len(rows), item))
    if batch is not None and not skipping:
        yield _make_run(batch, rows, source_file)
