# 발효조 센서 스트림 실시간 이상 탐지 파이프라인

## 1. 프로젝트 목표

발효조 여러 대의 센서 값을 실시간으로 수집·집계하고, 이상 배치를 감지해 API로 조회할 수 있는 데이터 파이프라인을 만든다.

## 2. 데이터

### 출처

- **IndPenSim** (Industrial-scale Penicillin Simulation): 10만 리터 규모 페니실린 발효 공정을 시뮬레이션한 공개 데이터
- 링크: https://data.mendeley.com/datasets/pdnjz7zz5x/1
- 논문: Goldrick et al. (2019), *Computers and Chemical Engineering* 130. https://doi.org/10.1016/j.compchemeng.2019.05.037

### 구성

https://www.google.com/url?sa=t&source=web&rct=j&url=https%3A%2F%2Fen.wikipedia.org%2Fwiki%2FBioreactor&ved=0CBcQjRxqFwoTCIDr0NnYyJgDFQAAAAAdAAAAABA3&opi=89978449<img width="439" height="455" alt="image" src="https://github.com/user-attachments/assets/03d1b73e-8467-4fb3-8ff5-41393bc1fb9b" />


| 항목 | 내용 |
| --- | --- |
| 규모 | 100배치, 압축 파일 약 500MB / 해제 시 약 2.5GB (공정 센서 + 라만 스펙트럼) |
| 주요 변수 | 온도, pH, 용존산소, 기질 농도, 페니실린 농도, 통기량, 교반 속도, 당 공급량 등 |
| 배치 1~30 | 레시피 기반 제어 |
| 배치 31~60 | 작업자 제어 |
| 배치 61~90 | 라만 기반 고급 공정 제어(APC) |
| 배치 91~100 | 결함이 포함된 배치 (이상 탐지의 정답 라벨로 사용) |

### 샘플 (Kafka 메시지 1건)

원본 CSV의 한 행을 발효조 ID와 이벤트 시각을 붙인 JSON 메시지로 변환해 보낸다. `event_time`은 재생 시작 시각에 공정 경과 시간(`process_time_h`)을 더한 값이다.

아래는 배치 17, 공정 시간 42.0h의 실제 원본 행이다.

```json
{
  "fermenter_id": "F-017",
  "batch_id": 17,
  "event_time": "2026-12-12T03:00:00Z",
  "process_time_h": 42.0,
  "temperature_k": 298.04,
  "ph": 6.491,
  "dissolved_oxygen_mg_l": 12.196,
  "substrate_g_l": 0.0025095,
  "penicillin_g_l": 2.8532,
  "aeration_rate_l_h": 60.0,
  "agitator_rpm": 100.0,
  "sugar_feed_rate_l_h": 51.0,
  "fault_ref": 0
}
```

[`samples/`](samples/)에 원본 행(CSV)과 변환한 메시지(JSON)가 있다. 모두 `scripts/extract_sample.py`로 원본에서 뽑았다.

| 파일 | 내용 |
| --- | --- |
| `indpensim_batch017_*` | 정상 배치 17, 42.0~42.8h (5행) |
| `indpensim_batch095_fault_*` | 결함 배치 95에서 `fault_ref = 1`인 구간 (3행) |

### 원본 데이터 주의점

원본 CSV(`100_Batches_IndPenSim_V3.csv`)는 헤더가 2,239칸인데 데이터 행은 2,237칸이다. 헤더의 `1- No Raman spec`, `1-Raman spec recorded` 두 칸은 원래 한 컬럼 이름이 쉼표로 잘린 것이고, 여기에 해당하는 데이터가 없다. 그래서 헤더 33번 이후는 데이터보다 두 칸 밀려 있다.

- 헤더 이름대로 `Batch ID`를 읽으면 라만 값이 읽힌다. 실제 배치 번호는 데이터 35번 칸이다.
- 공정 센서 컬럼(0~32번)은 위치가 맞는다.
- 그래서 Producer에서는 헤더 이름 대신 위치로 컬럼을 매핑하고, Spark 단계에서 스키마를 검증한다.

### 배치 / 실시간 구분

**배치 데이터를 실시간처럼 재생**한다. 원본은 정적 CSV이지만, Producer가 배치(발효 1회분)마다 발효조 ID를 부여하고 여러 배치를 동시에 배속 재생해서 "발효조 수십 대가 동시에 돌아가는 공장"의 센서 스트림을 만든다. 재생 배속과 동시 발효조 수는 파라미터로 두어 로드 테스트에 사용한다.

> 원본 데이터 파일은 용량이 커서 레포에 올리지 않는다 (`data/`는 `.gitignore` 처리).

### 데이터 받기

1. 브라우저에서 위 Mendeley 링크로 들어가 `100_Batches_IndPenSim.zip`(약 500MB)을 내려받는다. Cloudflare 확인 때문에 `curl`로는 받을 수 없다.
2. 압축을 풀어 `data/raw/`에 넣는다. 안에 `100_Batches_IndPenSim_V3.csv`(약 2.5GB)와 `100_Batches_IndPenSim_Statistics.csv`가 있다.
3. 샘플을 추출한다.
   ```bash
   python scripts/extract_sample.py data/raw/100_Batches_IndPenSim_V3.csv --batch 17 --from-hour 42 --rows 5
   python scripts/extract_sample.py data/raw/100_Batches_IndPenSim_V3.csv --batch 95 --fault-only --rows 3
   ```

## 3. 파이프라인 흐름

```mermaid
flowchart LR
    A[IndPenSim CSV<br/>100배치] --> B[Producer<br/>배속 재생]
    B --> C[(Kafka<br/>sensor.raw)]
    C --> D[Spark Structured Streaming<br/>검증 · 윈도우 집계]
    D --> E[(PostgreSQL)]
    D -. 파싱 실패 .-> F[(Kafka<br/>sensor.dlq)]
    G[Airflow] -->|일 단위 요약 · 재학습 · 재처리| E
    E --> H[이상 탐지<br/>PyOD]
    H --> I[FastAPI]
```

1. **수집**: Producer가 CSV 행을 JSON 메시지로 변환해 Kafka 토픽 `sensor.raw`로 전송 (key = 발효조 ID)
2. **처리**: Spark Structured Streaming이 스키마 검증, 결측·지연 도착 처리, 발효조별 윈도우 집계(평균, 변화율)를 수행. 파싱에 실패한 메시지는 `sensor.dlq`로 분리
3. **저장**: 원시 측정값, 윈도우 집계, 이상 감지 결과를 PostgreSQL에 적재
4. **자동화**: Airflow가 일 단위 배치 요약, 정상 배치 기반 모델 재학습, 실패 건 재처리를 스케줄링
5. **서빙 (선택)**: 이상 점수를 계산해 FastAPI로 발효조별 상태 조회

## 4. 단계별 기술과 선정 이유

| 단계 | 기술 | 이유 |
| --- | --- | --- |
| 수집 | Kafka (local) | 발효조 ID를 key로 쓰면 발효조별 메시지 순서가 보장됨. 수집과 처리를 분리해 처리 쪽이 멈춰도 데이터가 유실되지 않고, 재생 배속을 올려 부하를 주기 쉬움 |
| 처리 | Spark Structured Streaming (local) | 이벤트 시각 기준 윈도우 집계와 워터마크로 지연 도착 데이터를 다룰 수 있음. 같은 코드로 스트리밍과 배치 재처리를 모두 할 수 있음 |
| 저장 | PostgreSQL | 집계 결과가 정형 데이터이고 API에서 발효조·시간 조건으로 조회해야 함. SQLite는 동시 쓰기에 약해 제외 |
| 워크플로우 | Airflow (local) | 일 단위 요약, 재학습, 실패 건 재처리처럼 의존성과 재시도가 필요한 배치 작업 관리 |
| 이상 탐지 (선택) | PyOD (Isolation Forest) | 라벨 없이 정상 배치만으로 학습 가능하고 가벼워서 로컬에서 실시간 점수 계산이 가능 |
| 서빙 (선택) | FastAPI | 비동기 처리와 자동 문서화. 응답 스키마를 타입으로 정의할 수 있음 |
| 모니터링 | 로그 기반 | 수집 시각과 적재 시각의 차이로 지연을 측정. 필요 시 Prometheus로 확장 |

### 고민 중인 부분

- **라만 스펙트럼 처리**: 메시지 크기가 커서 공정 센서와 토픽을 분리할지, 초기에는 제외하고 로드 테스트 단계에서 추가할지 검토 중
- **토픽 파티션 수**: 발효조 수 대비 파티션 수와 컨슈머 병렬도 결정 필요
- **저장 범위**: 원시 측정값 전체를 PostgreSQL에 넣을지, 집계 결과만 넣고 원시 데이터는 Parquet로 둘지

## 5. 진행 계획

| 회차 | 내용 |
| --- | --- |
| 2 | 데이터 및 구조 설계 |
| 3 | Kafka 수집 (Producer, 토픽 설계) |
| 4 | Spark 전처리 및 저장 |
| 5 | Airflow DAG |
| 6 | 로드 테스트 및 장애 대응 |
| 7 | 이상 탐지 모델, API 연동 |
| 8 | 최종 발표 |

## 레포 구조

```
.
├── README.md
├── data/            # 원본 데이터 (gitignore, 레포에 올리지 않음)
│   └── raw/
├── samples/         # 원본에서 뽑은 소량 샘플
└── scripts/
    └── extract_sample.py
```
