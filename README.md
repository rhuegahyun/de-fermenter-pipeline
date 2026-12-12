# 발효조 센서 스트림 실시간 이상 탐지 파이프라인

## 1. 프로젝트 목표

스케일과 목적물이 다른 여러 발효조의 센서 값을 실시간으로 수집·집계하고, 이상을 감지하면 바로 알람을 울리며 API로 상태를 조회할 수 있는 데이터 파이프라인을 만든다.

> **2차시 제출물**: [3. 데이터 수집 실행](#3-데이터-수집-실행-2차시) · [데이터 명세서 `docs/data-spec.md`](docs/data-spec.md) · [4. 아키텍처 (실행 경로 표시)](#4-파이프라인-흐름-아키텍처)

## 2. 데이터

실제 연구소·공장에서는 스케일과 목적물이 다른 반응조 여러 대가 동시에 돌아간다. 이를 흉내 내려고 공개 데이터 두 종류를 함께 쓴다 (1차시 피드백 반영).

| 소스 | 내용 | 스케일 | 동시 운전 | 측정 간격 | 이상 라벨 | 이용 조건 |
| --- | --- | --- | --- | --- | --- | --- |
| **IndPenSim** | 페니실린 생산 발효 시뮬레이션 100배치 | 100,000 L (생산) | 재생 시 배치 | 12분 | ✅ 행 단위 0/1 | CC BY 4.0 |
| **효모 배양** | 맥주 효모 2종 배양 52회 | 0.7 L ×4대 병렬 (실험실), 10 L (파일럿) | ✅ 실제로 4대 동시 | 30초 | 없음 | CC BY 4.0 |

### IndPenSim

- Industrial-scale Penicillin Simulation. 10만 리터 규모 페니실린 발효 공정을 시뮬레이션한 공개 데이터
- 링크: https://data.mendeley.com/datasets/pdnjz7zz5x/1
- 논문: Goldrick et al. (2019), *Computers and Chemical Engineering* 130. https://doi.org/10.1016/j.compchemeng.2019.05.037

<img width="439" height="455" alt="image" src="https://github.com/user-attachments/assets/03d1b73e-8467-4fb3-8ff5-41393bc1fb9b" />

| 항목 | 내용 |
| --- | --- |
| 규모 | 100배치, 113,935행. 압축 파일 약 500MB / 해제 시 약 2.5GB (공정 센서 + 라만 스펙트럼) |
| 주요 변수 | 온도, pH, 용존산소, 기질 농도, 페니실린 농도, 통기량, 교반 속도, 당 공급량 등 |
| 배치 1~30 | 레시피 기반 제어 |
| 배치 31~60 | 작업자 제어 |
| 배치 61~90 | 라만 기반 고급 공정 제어(APC) |
| 배치 91~100 | 결함이 포함된 배치. 결함 구간이 행 단위로 표시되어 있어 알람 평가의 정답으로 사용 |

**결함 패턴**: 결함 종류 라벨은 없다. 다만 결함 구간이 4가지 패턴(당 공급 중단, pH 제어 이상, 냉각 이상, 통기 중단으로 추정)으로 반복된다. 자세한 내용은 [명세서 4절](docs/data-spec.md#4-이상-라벨-indpensim)에 있다.

### 효모 배양 (Yeast cultivations)

- 상면발효 *S. cerevisiae*(W-68)와 하면발효 *S. pastorianus*(W-34/70)를 맥즙 배지에서 72–76시간 배양한 실험 데이터
- 30개 인라인 센서(pH, 용존산소, 온도, 교반, 용존 CO₂, 전도도, 유전율 스펙트럼 등)가 30초 간격으로 측정됨
- 링크: https://zenodo.org/records/19690248 (DOI 10.5281/zenodo.19690248)
- 관련 논문: https://doi.org/10.20944/preprints202611.0120.v1

### 원본 데이터 주의점

- **IndPenSim 컬럼 어긋남**: 헤더가 2,239칸인데 데이터는 2,237칸이다. 헤더 33번 이후가 두 칸 밀려 있어서, 헤더 이름대로 `Batch ID`를 읽으면 라만 값이 나온다. 그래서 수집기는 **컬럼 위치로** 읽는다.
- **효모 측정 공백**: 52개 run 중 15개에 6분 넘는 공백이 있다(최대 7.3시간). 같은 실험의 반응조들이 같은 시각에 함께 비는 경우가 많다.
- **효모 용존산소 음수**: 산소가 고갈된 구간에서 −1 % 근처까지 찍힌다. 저장은 하고 품질 플래그를 붙인다.

### 배치 / 실시간 구분

**배치 데이터를 실시간처럼 재생**한다. 원본은 정적 파일이지만, Producer가 여러 반응조의 run을 공정 경과 시간 순으로 섞어서 동시에 배속 재생한다. 이렇게 "스케일이 다른 반응조 수십 대가 동시에 돌아가는 공장"의 센서 스트림을 만든다. 재생 배속과 동시 반응조 수는 파라미터로 두어 로드 테스트에 쓴다.

데이터 규모 자체는 실시간 처리가 꼭 필요할 만큼 크지 않다. 이 프로젝트는 실제 공장처럼 반응조가 많고 측정이 계속 들어오는 상황을 **가정**하고, 그 흐름을 구현하는 것을 목표로 한다.

## 3. 데이터 수집 실행 (2차시)

원본 두 종류를 읽어 **공통 스키마 JSONL**로 저장한다. 저장 단위는 run(배치 1회분 / 반응조 1대의 배양 1회)이다.

### 실행 환경

| 항목 | 버전 |
| --- | --- |
| OS | macOS 15.1.1 (Apple Silicon) |
| Python | 3.14.6. 수집기는 **표준 라이브러리만** 사용 |
| Docker / Compose | 29.6.1 / v5.3.0 (Kafka 확인용, 선택) |
| Kafka | `apache/kafka:4.0.1` (KRaft 단일 브로커), Python 클라이언트 `kafka-python 2.2.15` |

### 데이터 받기

| 소스 | 받는 법 | 둘 곳 |
| --- | --- | --- |
| IndPenSim | 브라우저로 [Mendeley](https://data.mendeley.com/datasets/pdnjz7zz5x/1)에서 `100_Batches_IndPenSim.zip`(약 500MB) 받기. Cloudflare 확인 때문에 `curl` 불가 | 압축을 풀어 `data/raw/indpensim/` |
| 효모 | `curl -L -o data/raw/yeast_Dataset.zip "https://zenodo.org/records/19690248/files/Dataset.zip?download=1"` (258MB) | 압축을 풀어 `data/raw/yeast/` (`Time-axis aligned raw data tables/` 폴더가 보이게) |

### 실행 명령

```bash
python3 -m collector.collect                                # 전체 수집 (이미 받은 run은 건너뜀)
python3 -m collector.collect --source yeast                 # 소스 하나만
python3 -m collector.collect --max-runs 20 --interval 60    # 60초마다 20개씩, 끝날 때까지 반복
python3 -m collector.collect --reset                        # 체크포인트를 지우고 처음부터
```

### 저장 위치

| 경로 | 내용 |
| --- | --- |
| `data/collected/indpensim/PEN-B001.jsonl` … | IndPenSim run 100개 (약 118 MB) |
| `data/collected/yeast/YST-EXP001-R01.jsonl` … | 효모 run 52개 (약 618 MB) |
| `data/collected/_failed/{source}/{run_id}.jsonl` | 검증에 실패한 행과 사유 |
| `data/collected/_checkpoint.json` | 완료된 run 목록 (이어 받기용) |
| `logs/collect.log` | 실행 로그 |
| [`samples/collected/`](samples/collected/) | 레포에 올린 샘플 (정상·결함·실험실·파일럿·품질 플래그 각 3건) |

`data/`와 `logs/`는 `.gitignore`로 레포에서 제외한다.

### 실행 로그 (2026-12-12, 전체 수집)

| run | 저장 | 실패 | 품질 플래그 | 소요 시간 |
| --- | --- | --- | --- | --- |
| 152 (IndPenSim 100 + 효모 52) | **557,642** | **0** | 7,412 | **27.8초** |

```
2026-12-12 13:25:51 INFO 수집 시작 (round 1, source=all, max_runs=None)
2026-12-12 13:25:51 INFO run=PEN-B001 saved=1130 failed=0 flagged=0 elapsed=0.06s
2026-12-12 13:25:51 INFO run=PEN-B002 saved=1150 failed=0 flagged=0 elapsed=0.06s
...
2026-12-12 13:25:58 INFO run=PEN-B100 saved=1150 failed=0 flagged=0 elapsed=0.06s
2026-12-12 13:25:58 INFO run=YST-EXP001-R01 saved=9288 failed=0 flagged=1 elapsed=0.27s
...
2026-12-12 13:26:16 INFO run=YST-EXP012-R01 saved=8710 failed=0 flagged=3697 elapsed=0.40s
...
2026-12-12 13:26:19 INFO run=YST-EXP016-P saved=5162 failed=0 flagged=0 elapsed=0.33s
2026-12-12 13:26:19 INFO round 1 완료: runs=152 saved=557642 failed=0 flagged=7412
2026-12-12 13:26:19 INFO 전체 요약: runs=152 saved=557642 failed=0 flagged=7412 elapsed=27.8s
```

전체 로그: [`docs/run-log-2026-12-12.txt`](docs/run-log-2026-12-12.txt). 저장 건수는 원본 행 수(113,935 + 443,707)와 정확히 같다.

### 멈췄다 다시 켜면 이어서 받기

- run 하나를 `.tmp` 파일에 다 쓴 뒤 `rename`으로 확정하고, 그다음 체크포인트에 기록한다.
- 중간에 죽으면 쓰다 만 run은 체크포인트에 없으므로, 다시 켜면 그 run부터 처음부터 다시 받는다. 그래서 **중복도 누락도 없다.**
- 검증 결과: 수집 도중 강제 종료(`SIGKILL`)했다가 다시 켜서 끝까지 받았다. 우연히 세션이 끊겨 한 번 더 중단됐다. 두 번 모두 이어서 받았고, 최종 결과는 원본 행 수와 같고 중복 키 `(run_id, seq)`는 0건이었다.

```
2026-12-12 12:37:57 INFO run=PEN-B022 saved=1150 failed=0 flagged=0 elapsed=0.03s
>>> 6초 후 강제 종료 (SIGKILL)          # PEN-B023.jsonl.tmp만 남음, 체크포인트에는 B022까지
2026-12-12 12:38:08 INFO 수집 시작 (round 1, source=all, max_runs=None)
2026-12-12 12:38:13 INFO run=PEN-B023 saved=1320 failed=0 flagged=0 elapsed=5.37s   # B023부터 이어서
```

### 에러 처리

에러를 세 단계로 나눠, 일부가 깨져도 나머지는 계속 받는다. 실패한 부분만 나중에 다시 받는다.

| 단계 | 예 | 처리 |
| --- | --- | --- |
| **행** | 컬럼 수 불일치, 숫자가 아닌 값, 필수값 누락, pH·온도 범위 밖 | 사유와 함께 `_failed/`로 분리. run의 나머지 행은 계속 저장 |
| **run** | 필수 컬럼이 없는 파일, 읽기 권한 없음, 디스크 오류 | `.tmp`를 지우고 traceback을 로그에 남긴 뒤 다음 run으로. 체크포인트에 넣지 않으므로 **다음 실행 때 그 run만 다시 시도** |
| **소스** | 원본 파일·폴더 없음, 읽는 도중 파일 손상 | 그 소스만 멈추고 다음 소스로 |
| **프로세스** | Ctrl+C, 체크포인트 파일 손상 | Ctrl+C: 반쯤 쓴 파일 없이 종료(코드 130). 손상된 체크포인트: `.corrupt`로 보관하고 처음부터 |

종료 코드는 모두 성공 `0`, 실패한 run·소스가 있으면 `1`이다. 나중에 Airflow가 이 값으로 실패를 감지한다. `--interval` 반복 중에는 한 번 실패한 run을 같은 프로세스에서 다시 시도하지 않아 무한 반복이 없다.

**검증**: 원본이 깨끗해서 실제 실패는 0건이었다. 그래서 일부러 망가뜨린 입력으로 각 경로를 확인했다.

```
# 행 단위: 오류 4종이 사유별로 분리되고 나머지 6행은 저장
run=YST-EXP099-P saved=6 failed=4 flagged=0
  fail_reasons={'range:ph_not_0_14': 1, 'missing:temperature_c': 1, 'parse:column_count': 1, 'parse:value': 1}

# run·소스 단위: 필수 컬럼 누락 / 읽기 권한 없음 / 원본 없음이 섞여 있어도 나머지 run은 저장
ERROR source=indpensim 원본 없음: .../nope.csv — README의 '데이터 받기' 참고
INFO  run=YST-EXP001-R01 saved=20 failed=0 flagged=1
ERROR run=YST-EXP001-R02 실패 — 이 run은 건너뛰고 다음 run으로 (다음 실행 때 다시 시도)   KeyError: 'pH'
INFO  run=YST-EXP001-R03 saved=19 failed=1 flagged=0 fail_reasons={'parse:value': 1}         # 깨진 UTF-8 행 1개만 실패
ERROR run=YST-EXP001-R04 실패 — ...   PermissionError: [Errno 13] Permission denied
INFO  전체 요약: runs=2 saved=39 failed=1 flagged=1 failed_runs=2['YST-EXP001-R02', 'YST-EXP001-R04'] source_errors=['indpensim:missing']
(exit=1)

# 원인을 고치고 다시 실행: 실패했던 run 2개만 받음
INFO  source=yeast 이전에 완료된 run 2개는 건너뜀
INFO  run=YST-EXP001-R02 saved=20 failed=0 flagged=0
INFO  run=YST-EXP001-R04 saved=20 failed=0 flagged=0
(exit=0)

# 실제 데이터 수집 중 Ctrl+C
WARNING 중단됨 (Ctrl+C) — 완료된 run까지 저장됨. 다시 실행하면 이어서 받음. runs=8 saved=71358 failed=0 flagged=1
(exit=130, 남은 .tmp 0개)
```

### (선택) Kafka 토픽으로 보내고 Consumer로 확인

```bash
docker compose -f infra/docker-compose.yml up -d     # Kafka + Kafka UI (http://localhost:8085)
./infra/create_topics.sh                              # sensor.raw (파티션 6)
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python kafka_demo/producer.py --hours 2     # 반응조 7대의 0~2h 구간을 시간 순으로 섞어 전송
.venv/bin/python kafka_demo/consumer.py               # 처음부터 읽어 반응조별 건수·파티션·순서 확인
```

```
topic=sensor.raw runs=7 sent=876 failed=0 elapsed=0.34s
total=876 out_of_order=0
  PEN-B017         messages=   10 partition=[2]
  PEN-B095         messages=   10 partition=[0]
  YST-EXP002-R01   messages=  241 partition=[4]
  YST-EXP002-R02   messages=  241 partition=[2]
  YST-EXP002-R03   messages=  111 partition=[2]
  YST-EXP002-R04   messages=  111 partition=[1]
  YST-EXP013-P     messages=  152 partition=[0]
```

- 생산(12분 간격), 실험실 4대(30초), 파일럿 1대가 한 토픽에 섞여 들어간다.
- key가 `run_id`라서 반응조마다 항상 같은 파티션에 순서대로 들어간다(순서 어긋남 0건).
- R03·R04가 적은 이유는 0.9h부터 약 5.7시간의 측정 공백 때문이다.

## 4. 파이프라인 흐름 (아키텍처)

**굵은 화살표와 초록 상자가 2차시에 실제로 실행한 경로다.** 회색 점선 상자는 계획 단계다.

```mermaid
flowchart LR
    subgraph SRC[원본 데이터]
        A1[IndPenSim CSV<br/>100,000 L 생산 x100배치]
        A2[효모 CSV<br/>0.7 L x4대 병렬 · 10 L 파일럿]
    end
    A1 ==> COL[수집기<br/>collector.collect]
    A2 ==> COL
    COL ==> J[(JSONL<br/>data/collected)]
    COL -. 검증 실패 .-> FL[(_failed)]
    J ==> P[Producer<br/>다중 반응조 동시 재생]
    P ==> K[(Kafka<br/>sensor.raw)]
    K ==> CC[Consumer<br/>수신 확인]
    K --> S[Spark Structured Streaming<br/>검증 · 윈도우 집계 · 규칙 알람]
    S --> DB[(PostgreSQL)]
    S -. 파싱 실패 .-> DLQ[(Kafka<br/>sensor.dlq)]
    S --> AL[(Kafka<br/>alerts)]
    DB --> M[이상 탐지 모델<br/>PyOD]
    M --> AL
    AL --> N[알람 Consumer<br/>콘솔 · Slack]
    AF[Airflow] -->|일 요약 · 재학습 · 재처리| DB
    DB --> API[FastAPI]

    classDef done fill:#d1f2d9,stroke:#2e8b57,stroke-width:2px,color:#000
    classDef plan fill:#f5f5f5,stroke:#999,stroke-dasharray:4 3,color:#555
    class A1,A2,COL,J,FL,P,K,CC done
    class S,DB,DLQ,AL,M,N,AF,API plan
```

1. **수집** ✅: 수집기가 원본을 공통 스키마로 바꿔 JSONL로 저장한다. 검증에 실패한 행은 분리한다.
2. **전송** ✅ (확인용): Producer가 여러 반응조를 시간 순으로 섞어 `sensor.raw`로 보낸다(key = `run_id`). 3차시에 배속 재생과 `event_time` 부여를 붙여 본격 Producer로 바꾼다.
3. **처리**: Spark Structured Streaming이 스키마 검증, 지연 도착 처리, 반응조별 윈도우 집계를 한다. 규칙 기반 알람(임계값, 변화율, 데이터 미수신)을 `alerts` 토픽으로 낸다.
4. **저장**: 원시 측정값, 윈도우 집계, 알람 이력을 PostgreSQL에 적재한다.
5. **이상 탐지 / 알람**: 정상 run으로 학습한 모델의 점수도 `alerts`로 보낸다. 알람 Consumer가 콘솔이나 Slack으로 바로 알린다. IndPenSim 결함 라벨로 탐지 지연과 오탐률을 평가한다.
6. **자동화 / 서빙**: Airflow가 일 단위 요약, 재학습, 실패 건 재처리를 맡는다. FastAPI는 반응조별 상태를 조회한다.

### 1차시 대비 바뀐 점

| 바뀐 점 | 이유 |
| --- | --- |
| **효모 데이터 추가** (0.7 L ×4대, 10 L) | 피드백: 실제 연구소는 스케일·목적물이 다른 반응조가 동시에 돈다. 효모 데이터는 실제로 4대가 병렬로 운전됐고 30초 간격이라 스트림에 가깝다 |
| **공통 스키마 + `extras`** (메시지 형식 변경) | 소스마다 센서 구성과 단위가 다르다. 공통 필드(온도, pH, 용존산소, 교반)로 같은 알람 규칙을 적용하고, 나머지는 `extras`에 보존한다. 온도는 °C로 통일했고, 용존산소는 단위가 달라 필드를 나눴다 |
| **`alerts` 토픽과 알람 Consumer 추가** | 피드백: "이상 탐지 결과 조회"에서 "**실시간 알람**"으로 목표를 바꿨다. IndPenSim에 행 단위 결함 라벨이 있어 알람 성능을 잴 수 있다 |
| **수집 → JSONL 중간 저장** | 원본 파싱·검증(수집)과 재생(Producer)을 분리한다. 같은 입력으로 몇 번이든 재생할 수 있고, 다음 회차 Producer의 입력이 된다 |
| **Docker Compose로 인프라 구성** | 로컬에 Kafka·Java가 없다. 강의 예제(ex15)와 같은 `apache/kafka` KRaft 구성으로 띄우고, 이후 회차에서 Postgres·Spark·Airflow를 같은 파일에 추가한다 |

## 5. 단계별 기술과 선정 이유

| 단계 | 기술 | 상태 | 이유 |
| --- | --- | --- | --- |
| 수집 | Python 표준 라이브러리 (csv, json) | ✅ 2차시 | 원본이 파일이고 변환이 단순하다. 의존성이 없어 어디서나 바로 실행된다 |
| 메시지 큐 | Kafka 4.0 (Docker, KRaft) | ✅ 설치·확인 | 반응조 ID를 key로 쓰면 반응조별 순서가 보장된다. 수집과 처리를 분리해 처리 쪽이 멈춰도 데이터가 유실되지 않는다 |
| 처리 | Spark Structured Streaming | 4차시 | 이벤트 시각 기준 윈도우 집계와 워터마크로 지연 도착 데이터를 다룰 수 있다. 같은 코드로 배치 재처리도 된다 |
| 저장 | PostgreSQL | 4차시 | 집계 결과가 정형 데이터이고, 반응조·시간 조건으로 조회해야 한다 |
| 워크플로우 | Airflow | 5차시 | 일 단위 요약, 재학습, 재처리처럼 의존성과 재시도가 필요한 배치 작업을 관리한다 |
| 이상 탐지 | 규칙 기반 + PyOD (Isolation Forest) | 7차시 | 규칙은 해석이 쉬워 먼저 적용한다. 모델은 정상 run만으로 학습할 수 있다 |
| 알람 | Kafka `alerts` 토픽 + Consumer | 6–7차시 | 알람도 스트림으로 흘려 다른 소비자(대시보드, API)가 같이 쓸 수 있게 한다 |
| 서빙 | FastAPI | 7차시 | 비동기 처리와 자동 문서화를 지원한다 |

## 6. 예상 장애·부하와 대응 (선택)

| 상황 | 실제 근거 | 대응 방향 |
| --- | --- | --- |
| **수집기 중단** | 2차시 수집 중 실제로 두 번 중단됨 | run 단위로 원자적으로 저장하고 체크포인트를 남긴다. 다시 켜면 이어 받는다 (✅ 구현·검증) |
| **원본 파일 손상·권한 오류** | 검증용으로 일부러 만든 입력 | 행·run·소스 단계로 나눠 실패한 부분만 건너뛰고, 다음 실행 때 그 부분만 다시 받는다. 종료 코드 1로 스케줄러에 알린다 (✅ 구현·검증) |
| **센서·측정 시스템 데이터 끊김** | 효모 데이터에 최대 7.3시간 공백이 있고, 여러 반응조가 동시에 끊김 | 반응조별 마지막 수신 시각을 감시한다. 측정 간격의 N배 이상 안 들어오면 `no_data` 알람을 낸다. 여러 대가 동시에 끊기면 "측정 시스템 장애"로 묶어 한 번만 알린다 |
| **센서 영점 이상** | 효모 용존산소가 음수로 찍힘 | 버리지 않고 `quality_flags`로 표시한다. 알람 규칙에서 플래그가 붙은 값을 따로 다룬다 |
| **부하 증가** | 효모 1대가 분당 2건. 수십 대를 배속 재생하면 초당 수천 건 | key = `run_id`로 파티션을 나눈다(현재 6개). Consumer lag를 모니터링하며 파티션과 Consumer 수를 조정한다 (6차시 로드 테스트) |

## 7. 고민 중인 부분

- **물리 반응조 ID**: 지금은 run(운전 1회) 단위 ID만 있다. 재생할 때 같은 반응조에서 배치가 연달아 돌아가도록 `reactor_id`를 따로 둘지 3차시에 정한다.
- **결함 주입**: 라벨이 없는 효모 스트림에 IndPenSim의 4가지 결함 패턴을 넣어, 스케일이 달라도 알람이 동작하는지 볼지.
- **라만·오프라인 데이터**: 메시지가 크거나 드문 값이다. 별도 토픽으로 둘지 정해야 한다.
- **저장 범위**: 원시 측정값 전체를 PostgreSQL에 넣을지, 집계만 넣고 원시값은 Parquet로 둘지.
- **E. coli 데이터 추가 여부**: [Ambr 250 유가 배양 (0.25 L)](https://github.com/jonruh/Effects-of-glucose-oscillations-on-E.-coli)이 후보다. 온라인 센서 로그가 있는지 미확인이다.

## 8. 진행 계획

| 회차 | 내용 |
| --- | --- |
| 1 | 주제·데이터 선정 ✅ |
| 2 | 데이터 수집 실행, 데이터 명세서, Kafka 설치 ✅ |
| 3 | Kafka Producer (배속 재생, `event_time`, 토픽 설계) |
| 4 | Spark 전처리·윈도우 집계, PostgreSQL 저장 |
| 5 | Airflow DAG |
| 6 | 로드 테스트, 장애 대응, 규칙 기반 실시간 알람 |
| 7 | 이상 탐지 모델, 알람 평가, API |
| 8 | 최종 발표 |

## 레포 구조

```
.
├── README.md
├── requirements.txt          # Kafka 확인용 (수집기는 의존성 없음)
├── collector/                # 2차시 수집기
│   ├── collect.py            #   실행 진입점 (CLI, 로그, 반복 실행)
│   ├── common.py             #   검증 규칙, run 단위 저장, 체크포인트
│   └── sources/
│       ├── indpensim.py      #   IndPenSim 어댑터 (위치 기반 컬럼 매핑)
│       └── yeast.py          #   효모 어댑터
├── kafka_demo/               # 2차시 선택: Producer / Consumer 확인
├── infra/
│   ├── docker-compose.yml    # Kafka (KRaft) + Kafka UI
│   └── create_topics.sh
├── docs/
│   ├── data-spec.md          # 데이터 명세서
│   └── run-log-2026-12-12.txt
├── samples/
│   ├── collected/            # 2차시 수집 결과 샘플 (공통 스키마)
│   └── indpensim_*           # 1차시 원본 행 샘플
├── scripts/extract_sample.py # 1차시 샘플 추출 스크립트
└── data/  logs/              # 원본·수집 결과·로그 (gitignore)
```
