"""발효조 센서 데이터 수집기.

원본 파일을 읽어 공통 스키마 JSONL로 저장한다. 저장 단위는 실행(run) = 배치 1회분 / 반응조 1대.

    python -m collector.collect                       # 전체 수집 (이미 받은 run은 건너뜀)
    python -m collector.collect --max-runs 10         # 이번 실행에서 최대 10개 run만
    python -m collector.collect --max-runs 10 --interval 30   # 30초마다 10개씩, 끝날 때까지 반복
    python -m collector.collect --reset               # 체크포인트 초기화 후 처음부터
"""
import argparse
import logging
import time
from pathlib import Path

from .common import Checkpoint, RunWriter
from .sources import indpensim, yeast

ROOT = Path(__file__).resolve().parent.parent
log = logging.getLogger("collector")


def setup_logging(log_dir: Path):
    log_dir.mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(levelname)s %(message)s", "%Y-%m-%d %H:%M:%S")
    log.setLevel(logging.INFO)
    for h in (logging.StreamHandler(), logging.FileHandler(log_dir / "collect.log", encoding="utf-8")):
        h.setFormatter(fmt)
        log.addHandler(h)


def collect_once(args, ckpt: Checkpoint) -> tuple[dict, bool]:
    """한 번의 수집 실행. (합계, 남은 run 존재 여부)"""
    sources = {
        "indpensim": (indpensim, args.indpensim_csv),
        "yeast": (yeast, args.yeast_dir),
    }
    selected = list(sources) if args.source == "all" else [args.source]
    total = {"runs": 0, "saved": 0, "failed": 0, "flagged": 0, "skipped_runs": 0}
    budget = args.max_runs
    remaining = False

    for name in selected:
        mod, path = sources[name]
        if not Path(path).exists():
            log.error("원본 없음: %s (%s) — README의 '데이터 받기' 참고", name, path)
            continue
        done = ckpt.done(name)
        total["skipped_runs"] += len(done)
        t0 = time.perf_counter()  # 원본 읽기 시간까지 포함
        for run_id, buf, source_file in mod.iter_runs(Path(path), done):
            if budget is not None and budget <= 0:
                remaining = True
                break
            writer = RunWriter(args.out, name, run_id)
            mod.collect_run(buf, source_file, writer)
            res = writer.commit()
            ckpt.mark(name, run_id)
            total["runs"] += 1
            total["saved"] += res.saved
            total["failed"] += res.failed
            total["flagged"] += res.flagged
            log.info("run=%s saved=%d failed=%d flagged=%d elapsed=%.2fs%s",
                     run_id, res.saved, res.failed, res.flagged, time.perf_counter() - t0,
                     f" fail_reasons={res.fail_reasons}" if res.fail_reasons else "")
            t0 = time.perf_counter()
            if budget is not None:
                budget -= 1
        if remaining:
            break
    return total, remaining


def main():
    ap = argparse.ArgumentParser(description="발효조 센서 데이터 수집기")
    ap.add_argument("--source", choices=["all", "indpensim", "yeast"], default="all")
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
    ckpt = Checkpoint(ckpt_path)

    t0 = time.perf_counter()
    rounds = 0
    grand = {"runs": 0, "saved": 0, "failed": 0, "flagged": 0}
    while True:
        rounds += 1
        log.info("수집 시작 (round %d, source=%s, max_runs=%s)", rounds, args.source, args.max_runs)
        total, remaining = collect_once(args, ckpt)
        for k in grand:
            grand[k] += total[k]
        log.info("round %d 완료: runs=%d saved=%d failed=%d flagged=%d (이전에 완료되어 건너뛴 run=%d)",
                 rounds, total["runs"], total["saved"], total["failed"], total["flagged"], total["skipped_runs"])
        if not remaining or args.interval is None:
            break
        log.info("%.0f초 후 이어서 수집", args.interval)
        time.sleep(args.interval)

    log.info("전체 요약: runs=%d saved=%d failed=%d flagged=%d elapsed=%.1fs%s",
             grand["runs"], grand["saved"], grand["failed"], grand["flagged"], time.perf_counter() - t0,
             " (남은 run 있음 — 다시 실행하면 이어서 받음)" if remaining else "")


if __name__ == "__main__":
    main()
