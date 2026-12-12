"""효모 배양 데이터 (Zenodo 19690248) 어댑터.

원본: 'Time-axis aligned raw data tables/' 의 *_inline.csv (반응조별 파일 1개, 30초 간격)
파일명: EXP{번호}_{균주}_{small|pilot}-scale[_R{반응조}]_inline.csv
오프라인 측정(*_offline.csv, 하루 최대 3회)은 수집 대상이 아니다.
"""
import csv
import logging
import re
from pathlib import Path

from ..common import Run, RunMeta, make_record, to_float

SOURCE = "yeast"
log = logging.getLogger("collector")
SUBDIR = "Time-axis aligned raw data tables"
NAME_RE = re.compile(r"EXP(?P<exp>\d+)_(?P<strain>W-\d+)_(?P<scale>small|pilot)-scale(?:_R(?P<r>\d+))?_inline\.csv$")
CAP_RE = re.compile(r"C \((\d+)kHz\)")

# 균주 코드 -> 학명 (W-34/70은 대표적인 하면발효 라거 효모, W-68은 상면발효 밀맥주 효모)
STRAINS = {"W-68": "Saccharomyces cerevisiae", "W-3470": "Saccharomyces pastorianus"}
SCALES = {"small": ("lab", 0.7), "pilot": ("pilot", 10.0)}

# 공통 필드 -> 원본 컬럼 (없으면 run 전체 실패)
CORE_COLS = {
    "process_time_h": "Time (h)",
    "temperature_c": "Temperature (°C)",
    "ph": "pH",
    "do_pct_air_sat": "Dissolved O2 (% air sat)",
    "agitation_rpm": "Agitation rate (rpm)",
}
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
ANTIFOAM_FLAG, ANTIFOAM_VOL = "Antifoam", "Antifoam volume (mL)"  # 소형: 투입 여부 / 파일럿: 누적 mL


def run_id_of(meta: dict) -> str:
    suffix = f"R{int(meta['r']):02d}" if meta["r"] else "P"
    return f"YST-EXP{int(meta['exp']):03d}-{suffix}"


def _build_to_record(header: list, base: dict, fixed_extras: dict):
    """헤더에서 컬럼 위치를 한 번만 계산해 두고, 행은 위치로 읽는다."""
    pos = {h: i for i, h in enumerate(header)}
    core = {k: pos[col] for k, col in CORE_COLS.items()}  # 필수 컬럼이 없으면 KeyError -> run 실패
    extra = [(name, pos[col]) for col, name in EXTRA_COLS.items() if col in pos]
    caps = [(int(m.group(1)), i) for i, h in enumerate(header) if (m := CAP_RE.fullmatch(h))]
    cap_khz = [k for k, _ in caps]
    cap_idx = [i for _, i in caps]
    i_flag, i_vol = pos.get(ANTIFOAM_FLAG), pos.get(ANTIFOAM_VOL)

    def to_record(row: list, seq: int) -> dict:
        extras = {name: to_float(row[i]) for name, i in extra}
        extras["capacitance_khz"] = cap_khz
        extras["capacitance_pf_cm"] = [to_float(row[i]) for i in cap_idx]
        if i_flag is not None:
            extras["antifoam_added"] = row[i_flag].strip() == "True"
        if i_vol is not None:
            extras["antifoam_volume_ml"] = to_float(row[i_vol])
        extras.update(fixed_extras)
        return make_record(base, seq, extras=extras,
                           **{k: to_float(row[i]) for k, i in core.items()})  # 결함 라벨 없음

    return to_record


def _make_run(path: Path, m: dict) -> Run:
    scale_class, vol = SCALES[m["scale"]]
    meta = RunMeta(SOURCE, run_id_of(m), STRAINS.get(m["strain"], "unknown"), "yeast_biomass",
                   scale_class, vol, path.name)
    fixed_extras = {"experiment": f"EXP{int(m['exp']):03d}", "strain_code": m["strain"]}

    def load():
        # 파일 열기·헤더 읽기는 run 처리 안에서 한다 -> 실패해도 이 run만 실패하고 다음 run으로 넘어감
        f = open(path, encoding="utf-8", errors="replace", newline="")
        try:
            reader = csv.reader(f)
            header = next(reader)
            to_record = _build_to_record(header, meta.base(), fixed_extras)
        except BaseException:
            f.close()
            raise
        n = len(header)

        def rows():
            with f:
                for line_no, row in enumerate(reader, start=2):
                    # seq = 파일 안의 데이터 행 순번 (실패 행이 있어도 번호가 밀리지 않음)
                    yield line_no, line_no - 2, (row if len(row) == n else "parse:column_count")

        return rows(), to_record

    return Run(meta, load)


def iter_runs(data_dir: Path, skip: set):
    files = sorted((data_dir / SUBDIR).glob("*_inline.csv"))
    if not files:
        raise FileNotFoundError(f"인라인 CSV가 없음: {data_dir / SUBDIR}")
    for path in files:
        m = NAME_RE.search(path.name)
        if not m:
            log.warning("파일명 규칙과 맞지 않아 건너뜀: %s", path.name)
            continue
        if run_id_of(m.groupdict()) not in skip:
            yield _make_run(path, m.groupdict())
