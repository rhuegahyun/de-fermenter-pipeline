"""효모 배양 데이터 (Zenodo 19690248) 어댑터.

원본: 'Time-axis aligned raw data tables/' 의 *_inline.csv (반응조별 파일 1개, 30초 간격)
파일명: EXP{번호}_{균주}_{small|pilot}-scale[_R{반응조}]_inline.csv
오프라인 측정(*_offline.csv, 하루 최대 3회)은 이번 수집 대상에서 제외한다.
"""
import csv
import re
from pathlib import Path

from ..common import now_utc, to_float

SOURCE = "yeast"
NAME_RE = re.compile(r"EXP(?P<exp>\d+)_(?P<strain>W-\d+)_(?P<scale>small|pilot)-scale(?:_R(?P<r>\d+))?_inline\.csv$")

# 균주 코드 -> 학명 (W-34/70은 대표적인 하면발효 라거 효모, W-68은 상면발효 밀맥주 효모)
STRAINS = {
    "W-68": "Saccharomyces cerevisiae",
    "W-3470": "Saccharomyces pastorianus",
}
SCALES = {"small": ("lab", 0.7), "pilot": ("pilot", 10.0)}

EXTRA_COLS = {
    "Dissolved CO2 (%-sat)": "dco2_pct_sat",
    "Transmission (arb. Unit)": "transmission_au",
    "Reflection (arb. Unit)": "reflection_au",
    "Conductivity (mS/cm)": "conductivity_ms_cm",
    "Permittivity (pF/cm)": "permittivity_pf_cm",
    "fc (kHz)": "cole_fc_khz",
    "DeltaEps (pF/cm)": "cole_delta_eps_pf_cm",
    "Alpha": "cole_alpha",
    "Fitting Quality (Cole fit R2)": "cole_fit_r2",
    "Fitting Error (Cole fit RMSE)": "cole_fit_rmse",
}
CAP_RE = re.compile(r"C \((\d+)kHz\)")


def run_id_of(meta) -> str:
    suffix = f"R{int(meta['r']):02d}" if meta["r"] else "P"
    return f"YST-EXP{int(meta['exp']):03d}-{suffix}"


def list_files(data_dir: Path):
    files = []
    for p in sorted((data_dir / "Time-axis aligned raw data tables").glob("*_inline.csv")):
        m = NAME_RE.search(p.name)
        if m:
            files.append((p, m.groupdict()))
    return files


def iter_runs(data_dir: Path, skip: set):
    for path, meta in list_files(data_dir):
        rid = run_id_of(meta)
        if rid in skip:
            continue
        yield rid, (path, meta), path.name


def to_record(d: dict, header, meta, rid, seq, source_file):
    scale_class, vol = SCALES[meta["scale"]]
    extras = {name: to_float(d.get(col)) for col, name in EXTRA_COLS.items()}
    # 정전용량 스펙트럼 17개 주파수 -> 배열로 묶음
    caps = [(int(m.group(1)), d[h]) for h in header if (m := CAP_RE.fullmatch(h))]
    extras["capacitance_khz"] = [k for k, _ in caps]
    extras["capacitance_pf_cm"] = [to_float(v) for _, v in caps]
    # 소형은 소포제 투입 여부(bool), 파일럿은 누적 투입량(mL)
    if "Antifoam" in d:
        extras["antifoam_added"] = d["Antifoam"].strip() == "True"
    if "Antifoam volume (mL)" in d:
        extras["antifoam_volume_ml"] = to_float(d["Antifoam volume (mL)"])
    extras["experiment"] = f"EXP{int(meta['exp']):03d}"
    extras["strain_code"] = meta["strain"]

    return {
        "source": SOURCE,
        "run_id": rid,
        "seq": seq,
        "organism": STRAINS.get(meta["strain"], "unknown"),
        "product": "yeast_biomass",
        "scale_class": scale_class,
        "nominal_volume_l": vol,
        "process_time_h": to_float(d.get("Time (h)")),
        "temperature_c": to_float(d.get("Temperature (°C)")),
        "ph": to_float(d.get("pH")),
        "do_mg_l": None,
        "do_pct_air_sat": to_float(d.get("Dissolved O2 (% air sat)")),
        "agitation_rpm": to_float(d.get("Agitation rate (rpm)")),
        "aeration_l_h": None,
        "extras": extras,
        "label": {"fault_ref": None},  # 결함 라벨 없음
        "source_file": source_file,
        "ingest_time": now_utc(),
    }


def collect_run(buf, source_file, writer):
    path, meta = buf
    rid = run_id_of(meta)
    with open(path, encoding="utf-8", newline="") as f:
        reader = csv.reader(f)
        header = next(reader)
        for line_no, row in enumerate(reader, start=2):
            seq = line_no - 2  # 원본 파일 안의 데이터 행 순번 (실패 행이 있어도 번호가 밀리지 않음)
            if len(row) != len(header):
                writer.fail_raw("parse:column_count", {"line": line_no, "cols": len(row)})
                continue
            d = dict(zip(header, row))
            try:
                rec = to_record(d, header, meta, rid, seq, source_file)
            except (ValueError, KeyError) as e:
                writer.fail_raw("parse:value", {"line": line_no, "error": str(e)})
                continue
            writer.write(rec)
