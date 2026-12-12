"""수집기 공통 부분: 레코드 검증, 실행(run) 단위 저장, 체크포인트."""
import json
import math
import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

REQUIRED_NUMERIC = ["process_time_h", "temperature_c", "ph", "agitation_rpm"]


def now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


def to_float(v):
    """문자열 -> float. 빈 값·NaN은 None."""
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return None if isinstance(v, float) and math.isnan(v) else float(v)
    v = str(v).strip()
    if v == "" or v.lower() == "nan":
        return None
    x = float(v)  # 숫자가 아니면 ValueError -> 호출한 쪽에서 실패 처리
    return None if math.isnan(x) else x


def validate(rec: dict) -> tuple[str | None, list[str]]:
    """(실패 사유 또는 None, 품질 플래그 목록)

    실패(hard): 저장하지 않고 _failed로 분리
    플래그(soft): 저장하되 quality_flags에 표시
    """
    for k in REQUIRED_NUMERIC:
        if rec.get(k) is None:
            return f"missing:{k}", []
    if rec.get("do_mg_l") is None and rec.get("do_pct_air_sat") is None:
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
    do_pct = rec.get("do_pct_air_sat")
    if do_pct is not None and not 0 <= do_pct <= 100:
        flags.append("do_pct_out_of_0_100")
    do_mg = rec.get("do_mg_l")
    if do_mg is not None and do_mg < 0:
        flags.append("do_mg_l_negative")
    return None, flags


@dataclass
class RunResult:
    run_id: str
    saved: int = 0
    failed: int = 0
    flagged: int = 0
    fail_reasons: dict = field(default_factory=dict)


class RunWriter:
    """실행(run) 하나를 임시 파일에 쓰고, 끝나면 rename으로 확정한다.

    중간에 죽으면 .tmp만 남고 체크포인트에 기록되지 않으므로,
    다시 실행하면 그 run을 처음부터 다시 받는다 (중복 저장 없음).
    """

    def __init__(self, out_dir: Path, source: str, run_id: str):
        self.final = out_dir / source / f"{run_id}.jsonl"
        self.failed_final = out_dir / "_failed" / source / f"{run_id}.jsonl"
        self.final.parent.mkdir(parents=True, exist_ok=True)
        self.failed_final.parent.mkdir(parents=True, exist_ok=True)
        self.tmp = self.final.with_suffix(".jsonl.tmp")
        self.failed_tmp = self.failed_final.with_suffix(".jsonl.tmp")
        self.f = open(self.tmp, "w", encoding="utf-8")
        self.ff = None
        self.result = RunResult(run_id)

    def write(self, rec: dict):
        reason, flags = validate(rec)
        if reason:
            if self.ff is None:
                self.ff = open(self.failed_tmp, "w", encoding="utf-8")
            self.ff.write(json.dumps({"reason": reason, "record": rec}, ensure_ascii=False) + "\n")
            self.result.failed += 1
            self.result.fail_reasons[reason] = self.result.fail_reasons.get(reason, 0) + 1
            return
        rec["quality_flags"] = flags
        if flags:
            self.result.flagged += 1
        self.f.write(json.dumps(rec, ensure_ascii=False) + "\n")
        self.result.saved += 1

    def fail_raw(self, reason: str, raw: dict):
        """파싱 단계에서 레코드를 만들지 못한 행."""
        if self.ff is None:
            self.ff = open(self.failed_tmp, "w", encoding="utf-8")
        self.ff.write(json.dumps({"reason": reason, "raw": raw}, ensure_ascii=False) + "\n")
        self.result.failed += 1
        self.result.fail_reasons[reason] = self.result.fail_reasons.get(reason, 0) + 1

    def commit(self) -> RunResult:
        self.f.close()
        os.replace(self.tmp, self.final)
        if self.ff:
            self.ff.close()
            os.replace(self.failed_tmp, self.failed_final)
        return self.result


class Checkpoint:
    """완료된 run_id 목록을 소스별로 기록 (원자적 저장)."""

    def __init__(self, path: Path):
        self.path = path
        self.data = json.loads(path.read_text()) if path.exists() else {}

    def done(self, source: str) -> set:
        return set(self.data.get(source, []))

    def mark(self, source: str, run_id: str):
        self.data.setdefault(source, [])
        if run_id not in self.data[source]:
            self.data[source].append(run_id)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, indent=1))
        os.replace(tmp, self.path)
