"""발효조 센서 데이터 수집기.

원본 파일을 읽어 공통 스키마 JSONL로 저장한다. 저장 단위는 run = 배치 1회분 / 반응조 1대의 배양 1회.

    python -m collector.collect                       # 전체 수집 (이미 받은 run은 건너뜀)
    python -m collector.collect --max-runs 10         # 이번 실행에서 최대 10개 run만
    python -m collector.collect --max-runs 10 --interval 30   # 30초마다 10개씩, 끝날 때까지 반복
    python -m collector.collect --reset               # 체크포인트 초기화 후 처음부터

에러 처리 단계
    행   : 깨진 행은 _failed/에 사유와 함께 분리하고 run의 나머지 행은 계속 받는다 (common.collect_rows)
    run  : run 하나가 예외로 실패하면 .tmp를 지우고 로그에 traceback을 남긴 뒤 다음 run으로 넘어간다.
           체크포인트에 넣지 않으므로 다음 실행 때 다시 시도한다 (process_run / collect_once)
    소스 : 원본 파일 자체를 못 읽으면 그 소스만 멈추고 다음 소스로 넘어간다 (collect_once)
    종료 : 모두 성공 0, 실패한 run·소스가 있으면 1, Ctrl+C 130 -> 스케줄러(Airflow 등)가 실패를 알 수 있다
"""
import argparse
import logging
import sys
import time
from pathlib import Path

from .common import Checkpoint, Run, RunWriter, Stats, collect_rows
from .sources import indpensim, yeast

ROOT = Path(__file__).resolve().parent.parent
log = logging.getLogger("collector")

# 소스 이름 -> (run 생성기, 원본 경로를 담은 인자 이름)
SOURCES = {
    "indpensim": (indpensim.iter_runs, "indpensim_csv"),
    "yeast": (yeast.iter_runs, "yeast_dir"),
}


def setup_logging(log_dir: Path):
    log_dir.mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%Y-%m-%d %H:%M:%S")
    log.setLevel(logging.INFO)
    for h in (logging.StreamHandler(), logging.FileHandler(log_dir / "collect.log", encoding="utf-8")):
        h.setFormatter(fmt)
        log.addHandler(h)


def process_run(run: Run, out: Path, ckpt: Checkpoint) -> Stats:
    """run 하나를 저장하고 체크포인트에 기록한다. 실패하면 .tmp를 지우고 예외를 그대로 올린다."""
    writer = None
    try:
        writer = RunWriter(out, run.meta)
        collect_rows(run, writer)
        stats = writer.commit()
    except BaseException:  # Ctrl+C 포함: 반쯤 쓴 파일을 남기지 않는다
        if writer:
            writer.abort()
        raise
    ckpt.mark(run.meta.source, run.meta.run_id)
    return stats


def collect_once(args, ckpt: Checkpoint, given_up: set, stats: Stats) -> bool:
    """한 번의 수집 실행. 결과는 stats에 바로 누적한다 (중간에 Ctrl+C가 와도 집계가 남도록). 반환: 남은 run 존재 여부

    given_up: 이번 프로세스에서 이미 실패한 run. --interval 반복 중 같은 run을 계속 다시 시도하지 않는다.
    """
    budget = args.max_runs
    remaining = False
    selected = list(SOURCES) if args.source == "all" else [args.source]

    for name in selected:
        iter_runs, path_arg = SOURCES[name]
        path = getattr(args, path_arg)
        if not path.exists():
            log.error("source=%s 원본 없음: %s — README의 '데이터 받기' 참고", name, path)
            stats.source_errors.append(f"{name}:missing")
            continue
        done = ckpt.done(name)
        if done:
            log.info("source=%s 이전에 완료된 run %d개는 건너뜀", name, len(done))

        t0 = time.perf_counter()  # 원본 읽기 시간까지 포함
        try:
            for run in iter_runs(path, done | given_up):
                if budget is not None and budget <= 0:
                    remaining = True
                    break
                rid = run.meta.run_id
                try:
                    res = process_run(run, args.out, ckpt)
                except Exception:
                    log.exception("run=%s 실패 — 이 run은 건너뛰고 다음 run으로 (다음 실행 때 다시 시도)", rid)
                    stats.failed_runs.append(rid)
                    given_up.add(rid)
                else:
                    stats.add(res)
                    log.info("run=%s saved=%d failed=%d flagged=%d elapsed=%.2fs%s",
                             rid, res.saved, res.failed, res.flagged, time.perf_counter() - t0,
                             f" fail_reasons={res.fail_reasons}" if res.fail_reasons else "")
                if budget is not None:
                    budget -= 1
                t0 = time.perf_counter()
        except Exception:
            log.exception("source=%s 원본 읽기 실패 — 이 소스의 남은 run은 다음 실행 때 다시 시도", name)
            stats.source_errors.append(name)
        if remaining:
            break
    return remaining


def main() -> int:
    ap = argparse.ArgumentParser(description="발효조 센서 데이터 수집기")
    ap.add_argument("--source", choices=["all", *SOURCES], default="all")
    ap.add_argument("--indpensim-csv", type=Path,
                    default=ROOT / "data/raw/indpensim/100_Batches_IndPenSim_V3.csv")
    ap.add_argument("--yeast-dir", type=Path, default=ROOT / "data/raw/yeast")
    ap.add_argument("--out", type=Path, default=ROOT / "data/collected")
    ap.add_argument("--max-runs", type=int, default=None, help="한 번에 받을 최대 run 수")
    ap.add_argument("--interval", type=float, default=None, help="초 단위. 지정하면 남은 run이 없을 때까지 반복")
    ap.add_argument("--reset", action="store_true", help="체크포인트를 지우고 처음부터")
    args = ap.parse_args()

    setup_logging(ROOT / "logs")
    args.out.mkdir(parents=True, exist_ok=True)
    ckpt_path = args.out / "_checkpoint.json"
    if args.reset and ckpt_path.exists():
        ckpt_path.unlink()
        log.info("체크포인트 초기화")
    ckpt = Checkpoint(ckpt_path, log)

    t0 = time.perf_counter()
    grand, given_up, remaining = Stats(), set(), False
    try:
        for rnd in range(1, sys.maxsize):
            log.info("수집 시작 (round %d, source=%s, max_runs=%s)", rnd, args.source, args.max_runs)
            stats = Stats()
            try:
                remaining = collect_once(args, ckpt, given_up, stats)
            finally:
                grand.add(stats)
            log.info("round %d 완료: %s", rnd, stats.summary())
            if not remaining or args.interval is None:
                break
            log.info("%.0f초 후 이어서 수집", args.interval)
            time.sleep(args.interval)
    except KeyboardInterrupt:
        log.warning("중단됨 (Ctrl+C) — 완료된 run까지 저장됨. 다시 실행하면 이어서 받음. %s", grand.summary())
        return 130

    log.info("전체 요약: %s elapsed=%.1fs%s", grand.summary(), time.perf_counter() - t0,
             " (남은 run 있음 — 다시 실행하면 이어서 받음)" if remaining else "")
    if not grand.ok:
        log.error("실패한 run 또는 소스가 있음 — 원인을 고친 뒤 다시 실행하면 그 부분만 다시 받음")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
