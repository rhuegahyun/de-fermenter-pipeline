"""수집기 공통 부분: 레코드 스키마, 검증, 행 처리, run 단위 저장, 체크포인트, 집계."""
import json
import math
import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Iterable

REQUIRED_NUMERIC = ("process_time_h", "temperature_c", "ph", "agitation_rpm")
ROW_ERRORS = (ValueError, IndexError, KeyError)  # 행 하나를 레코드로 바꾸다 날 수 있는 예외


def now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def to_float(v: str):
    """원본 문자열 -> float. 빈 값·NaN은 None, 숫자가 아니면 ValueError."""
    v = v.strip()
    if not v or v.lower() == "nan":
        return None
    x = float(v)
    return None if math.isnan(x) else x


# ---------------------------------------------------------------- 스키마
@dataclass(frozen=True)
class RunMeta:
    """run 하나 동안 바뀌지 않는 필드. 레코드마다 다시 만들지 않고 복사해서 쓴다."""
    source: str
    run_id: str
    organism: str
    product: str
    scale_class: str
    nominal_volume_l: float
    source_file: str

    def base(self) -> dict:
        return dict(self.__dict__)


def make_record(base: dict, seq: int, *, process_time_h, temperature_c, ph, agitation_rpm,
                do_mg_l=None, do_pct_air_sat=None, aeration_l_h=None, extras: dict, fault_ref=None) -> dict:
    """공통 스키마 레코드. 필드 구성은 이 함수 한 곳에서만 정한다 (docs/data-spec.md 1절)."""
    return {
        **base,
        "seq": seq,
        "process_time_h": process_time_h,
        "temperature_c": temperature_c,
        "ph": ph,
        "do_mg_l": do_mg_l,
        "do_pct_air_sat": do_pct_air_sat,
        "agitation_rpm": agitation_rpm,
        "aeration_l_h": aeration_l_h,
        "extras": extras,
        "label": {"fault_ref": fault_ref},
    }


@dataclass
class Run:
    """어댑터가 내보내는 run 하나.

    load() -> (rows, to_record)
      rows: (line_no, seq, row) 를 내보낸다. 파싱 단계에서 이미 실패한 행은 row 자리에 실패 사유(str)가 온다.
      to_record: (row, seq) -> 레코드
    파일 열기처럼 실패할 수 있는 준비 작업은 load() 안에서 한다 -> 실패가 이 run 하나로 끝난다.
    """
    meta: RunMeta
    load: Callable[[], tuple[Iterable[tuple[int, int, object]], Callable[[object, int], dict]]]


# ---------------------------------------------------------------- 검증
def validate(rec: dict) -> tuple[str | None, list[str]]:
    """(실패 사유 또는 None, 품질 플래그 목록)

    실패(hard): 물리적으로 불가능 -> 저장하지 않고 _failed로 분리
    플래그(soft): 센서 특성상 나올 수 있음 -> 저장하되 quality_flags에 표시
    """
    for k in REQUIRED_NUMERIC:
        if rec[k] is None:
            return f"missing:{k}", []
    do_mg, do_pct = rec["do_mg_l"], rec["do_pct_air_sat"]
    if do_mg is None and do_pct is None:
        return "missing:dissolved_oxygen", []
    if rec["process_time_h"] < 0:
        return "range:process_time_h<0", []
    if not 0 <= rec["ph"] <= 14:
        return "range:ph_not_0_14", []
    if not 0 <= rec["temperature_c"] <= 100:
        return "range:temperature_c_not_0_100", []
    if rec["agitation_rpm"] < 0:
        return "range:agitation_rpm<0", []

    flags = []
    if do_pct is not None and not 0 <= do_pct <= 100:
        flags.append("do_pct_out_of_0_100")
    if do_mg is not None and do_mg < 0:
        flags.append("do_mg_l_negative")
    return None, flags


# ---------------------------------------------------------------- 집계
@dataclass
class Stats:
    runs: int = 0
    saved: int = 0
    failed: int = 0
    flagged: int = 0
    fail_reasons: dict = field(default_factory=dict)
    failed_runs: list = field(default_factory=list)   # run 전체가 실패 (다음 실행 때 다시 시도)
    source_errors: list = field(default_factory=list)  # 소스 자체를 못 읽음

    def add(self, other: "Stats"):
        self.runs += other.runs
        self.saved += other.saved
        self.failed += other.failed
        self.flagged += other.flagged
        for k, v in other.fail_reasons.items():
            self.fail_reasons[k] = self.fail_reasons.get(k, 0) + v
        self.failed_runs += other.failed_runs
        self.source_errors += other.source_errors

    @property
    def ok(self) -> bool:
        return not self.failed_runs and not self.source_errors

    def summary(self) -> str:
        s = f"runs={self.runs} saved={self.saved} failed={self.failed} flagged={self.flagged}"
        if self.failed_runs:
            s += f" failed_runs={len(self.failed_runs)}{self.failed_runs}"
        if self.source_errors:
            s += f" source_errors={self.source_errors}"
        return s


# ---------------------------------------------------------------- 저장
class RunWriter:
    """run 하나를 .tmp 파일에 쓰고, 끝나면 rename으로 확정한다.

    - commit(): 끝까지 쓴 run만 확정 -> 이후 체크포인트에 기록
    - abort(): 도중에 실패하면 .tmp를 지운다 -> 다시 실행하면 그 run을 처음부터 다시 받음
    어느 쪽이든 반쯤 쓴 파일이 결과로 남지 않는다 (중복·누락 없음).
    """

    def __init__(self, out_dir: Path, meta: RunMeta):
        name = f"{meta.run_id}.jsonl"
        self.final = out_dir / meta.source / name
        self.failed_final = out_dir / "_failed" / meta.source / name
        self.tmp = self.final.with_name(name + ".tmp")
        self.failed_tmp = self.failed_final.with_name(name + ".tmp")
        self.final.parent.mkdir(parents=True, exist_ok=True)
        self.f = open(self.tmp, "w", encoding="utf-8")
        self.ff = None
        self.stats = Stats(runs=1)
        # 같은 run 안에서는 저장 시각이 같다 (행마다 시계를 읽지 않음)
        self.extra_fields = {"ingest_time": now_utc()}

    def write(self, rec: dict):
        reason, flags = validate(rec)
        if reason:
            self._fail(reason, {"record": rec})
            return
        rec.update(self.extra_fields, quality_flags=flags)
        self.f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        self.stats.saved += 1
        if flags:
            self.stats.flagged += 1

    def fail_raw(self, reason: str, raw: dict):
        """파싱 단계에서 레코드를 만들지 못한 행."""
        self._fail(reason, {"raw": raw})

    def _fail(self, reason: str, payload: dict):
        if self.ff is None:
            self.failed_final.parent.mkdir(parents=True, exist_ok=True)
            self.ff = open(self.failed_tmp, "w", encoding="utf-8")
        self.ff.write(json.dumps({"reason": reason, **payload}, ensure_ascii=False) + "\n")
        self.stats.failed += 1
        self.stats.fail_reasons[reason] = self.stats.fail_reasons.get(reason, 0) + 1

    def commit(self) -> Stats:
        self.f.close()
        os.replace(self.tmp, self.final)
        if self.ff:
            self.ff.close()
            os.replace(self.failed_tmp, self.failed_final)
        elif self.failed_final.exists():
            self.failed_final.unlink()  # 이전 실행의 실패 기록이 이번엔 없으면 정리
        return self.stats

    def abort(self):
        for fh, path in ((self.f, self.tmp), (self.ff, self.failed_tmp)):
            if fh:
                fh.close()
                path.unlink(missing_ok=True)


def collect_rows(run: Run, writer: RunWriter):
    """어댑터가 내보낸 행을 레코드로 바꿔 저장한다. 행 하나가 깨져도 run의 나머지는 계속 받는다."""
    rows, to_record = run.load()
    for line_no, seq, row in rows:
        if isinstance(row, str):  # 파싱 단계에서 이미 실패
            writer.fail_raw(row, {"line": line_no})
            continue
        try:
            rec = to_record(row, seq)
        except ROW_ERRORS as e:
            writer.fail_raw("parse:value", {"line": line_no, "error": str(e)})
            continue
        writer.write(rec)


# ---------------------------------------------------------------- 체크포인트
class Checkpoint:
    """완료된 run_id 목록을 소스별로 기록 (원자적 저장)."""

    def __init__(self, path: Path, log=None):
        self.path = path
        self.data: dict[str, list] = {}
        if path.exists():
            try:
                self.data = json.loads(path.read_text(encoding="utf-8"))
            except (json.JSONDecodeError, UnicodeDecodeError):
                # 깨진 체크포인트: 보관해 두고 처음부터 (run 파일은 덮어쓰므로 중복 없음)
                backup = path.with_name(path.name + ".corrupt")
                os.replace(path, backup)
                if log:
                    log.error("체크포인트가 깨져 있어 %s로 옮기고 처음부터 수집", backup.name)

    def done(self, source: str) -> set:
        return set(self.data.get(source, ()))

    def mark(self, source: str, run_id: str):
        runs = self.data.setdefault(source, [])
        if run_id in runs:
            return
        runs.append(run_id)
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(json.dumps(self.data, indent=1), encoding="utf-8")
        os.replace(tmp, self.path)
