# 데이터 명세서 (초안, 2차시)

2차시에 실제로 수집·저장한 데이터만 정리함.

| 소스 | 무엇 | 스케일 | 저장 위치 |
| --- | --- | --- | --- |
| `indpensim` | 페니실린 생산 발효 시뮬레이션 100배치 | 100,000 L (생산) | `data/collected/indpensim/{run_id}.jsonl` |
| `yeast` | 맥주 효모 배양 실험 52회 | 0.7 L ×4대 병렬 (실험실), 10 L (파일럿) | `data/collected/yeast/{run_id}.jsonl` |

두 소스 모두 **공통 스키마**로 저장하고, 반응조마다 다른 값은 `extras`에 넣음. 저장 단위 run = 배치 1회분 / 반응조 1대의 배양 1회.

---

## 1. 데이터 사전

### 예시 1건 (IndPenSim, 결함 배치 95, 결함 구간)

```json
{
  "source": "indpensim",
  "run_id": "PEN-B095",
  "seq": 99,
  "organism": "Penicillium chrysogenum",
  "product": "penicillin",
  "scale_class": "production",
  "nominal_volume_l": 100000,
  "process_time_h": 20.0,
  "temperature_c": 24.7,
  "ph": 6.5177,
  "do_mg_l": 13.18,
  "do_pct_air_sat": null,
  "agitation_rpm": 100.0,
  "aeration_l_h": 42.0,
  "extras": { "sugar_feed_l_h": 2.0, "substrate_g_l": 0.0026525, "penicillin_g_l": 0.016478, "control_strategy": "recipe_with_faults", "...": "..." },
  "label": { "fault_ref": 1 },
  "source_file": "100_Batches_IndPenSim_V3.csv",
  "ingest_time": "2026-12-12T04:25:57.964945Z",
  "quality_flags": []
}
```

효모 예시는 [`samples/collected/`](../samples/collected/) 참고 (실험실·파일럿·용존산소 플래그).

### 공통 필드

| 필드 | 타입 | 필수 | 설명 | 원본 필드 (IndPenSim / 효모) |
| --- | --- | --- | --- | --- |
| `source` | string | ✅ | 데이터 소스 (`indpensim`, `yeast`) | 수집기가 부여 |
| `run_id` | string | ✅ | 반응조 1회 운전 ID. `PEN-B017`, `YST-EXP002-R03`, `YST-EXP013-P` | `Batch ID` (데이터 35번 칸) / 파일명의 EXP·R |
| `seq` | int | ✅ | run 안에서의 원본 행 순번 (0부터) | 행 위치 |
| `organism` | string | ✅ | 균주 | 고정값 / 파일명 균주 코드 (W-68, W-3470) |
| `product` | string | ✅ | 목적물 (`penicillin`, `yeast_biomass`) | 고정값 |
| `scale_class` | string | ✅ | `production` / `pilot` / `lab` | 고정값 / 파일명 small·pilot |
| `nominal_volume_l` | float | ✅ | 반응조 공칭 부피 (L) | 고정값 (100000 / 0.7 / 10) |
| `process_time_h` | float | ✅ | 접종 후 경과 시간 (h) | `Time (h)` |
| `temperature_c` | float | ✅ | 배양액 온도 (°C) | `Temperature(T:K)` − 273.15 / `Temperature (°C)` |
| `ph` | float | ✅ | pH | `pH(pH:pH)` / `pH` |
| `do_mg_l` | float \| null | 둘 중 하나 ✅ | 용존산소 (mg/L). IndPenSim만 | `Dissolved oxygen concentration(DO2:mg/L)` |
| `do_pct_air_sat` | float \| null | 둘 중 하나 ✅ | 용존산소 (% 공기 포화). 효모만 | `Dissolved O2 (% air sat)` |
| `agitation_rpm` | float | ✅ | 교반 속도 (rpm) | `Agitator RPM(RPM:RPM)` / `Agitation rate (rpm)` |
| `aeration_l_h` | float \| null | | 통기량 (L/h). IndPenSim만 | `Aeration rate(Fg:L/h)` |
| `extras` | object | ✅ | 소스별 추가 값 (아래 표) | — |
| `label.fault_ref` | int \| null | | 결함 구간 여부 (0/1). 효모는 라벨 없음 → `null` | `Fault reference(Fault_ref:Fault ref)` |
| `source_file` | string | ✅ | 원본 파일명 | — |
| `ingest_time` | string (ISO 8601, UTC) | ✅ | 수집기가 이 run을 저장하기 시작한 시각 (run 안에서는 같은 값) | 수집기가 부여 |
| `quality_flags` | string[] | ✅ | 저장은 했지만 확인이 필요한 값 (아래 품질 규칙) | 수집기가 부여 |

> 용존산소는 두 소스 단위가 달라서(mg/L, % 포화) 필드를 나눔. 포화 농도를 모르는 상태에서 억지로 단위를 바꾸면 값이 틀릴 수 있어서 합치지 않음.

### `extras` (소스별)

| 소스 | 필드 | 설명 |
| --- | --- | --- |
| indpensim | `sugar_feed_l_h`, `acid_flow_l_h`, `base_flow_l_h`, `cooling_water_l_h`, `heating_water_l_h`, `water_injection_l_h`, `paa_flow_l_h`, `oil_flow_l_h`, `dumped_broth_l_h` | 각종 공급·배출 유량 (L/h) |
| indpensim | `substrate_g_l`, `penicillin_g_l` | 기질·페니실린 농도 (g/L) |
| indpensim | `vessel_volume_l`, `vessel_weight_kg`, `air_head_pressure_bar`, `generated_heat_kj` | 반응조 상태 |
| indpensim | `co2_offgas_pct`, `o2_offgas_frac`, `our_g_min`, `cer_g_h`, `nh3_shots_kg` | 배기가스·호흡 지표 |
| indpensim | `*_offline_*` (5개) | 오프라인 측정값. **값이 있을 때만** 들어감 (원본 98% 결측) |
| indpensim | `control_strategy` | `recipe`(1–30), `operator`(31–60), `raman_apc`(61–90), `recipe_with_faults`(91–100) |
| yeast | `dco2_pct_sat`, `conductivity_ms_cm`, `permittivity_pf_cm`, `transmission_au`, `reflection_au` | 인라인 센서 |
| yeast | `cole_*` (5개), `capacitance_khz` / `capacitance_pf_cm` (17개 주파수 배열) | 유전율(바이오매스) 센서 |
| yeast | `antifoam_added` (실험실, bool) / `antifoam_volume_ml` (파일럿, 누적 mL) | 소포제 |
| yeast | `experiment`, `strain_code` | 실험 번호, 균주 코드 |

이번 수집에서 뺀 것
- IndPenSim 라만 스펙트럼 2,200칸: 메시지가 너무 커짐. 별도 토픽으로 둘지 3차시에 결정
- 효모 오프라인 측정(`*_offline.csv`, 하루 최대 3회): 3차시 이후 "실험실 분석 결과" 스트림으로 추가 검토 중

---

## 2. 발생과 식별

| 항목 | IndPenSim | 효모 |
| --- | --- | --- |
| 측정 간격 | 0.2 h (12분) | 30초 (일부 60초) |
| run 수 | 100 | 52 (실험실 48 = 12실험 × 4대, 파일럿 4) |
| run당 행 수 / 길이 | 835–1,450행 / 167–290 h | 4,848–9,288행 / 69–77 h |
| 총 행 수 | 113,935 | 443,707 |
| 저장 용량 (JSONL) | 약 118 MB | 약 618 MB |
| 동시 운전 | 원본은 배치별 독립 (재생 시 동시 운전으로 배치) | 같은 실험의 R01–R04는 **실제로 동시에** 돌았음 |

- **식별 키**: `(run_id, seq)`. 전체 데이터에서 중복 0건 확인. `(run_id, process_time_h)`도 중복이 없어서 보조 키로 사용 가능
- **측정 공백**: 효모 52개 run 중 15개에 6분 넘는 공백 있음. 가장 긴 건 `YST-EXP015-P` 13.2 h 지점부터 7.3 h. 같은 실험 반응조 여러 대가 같은 시각에 같이 비는 경우가 많음 (EXP010은 4대 모두, EXP002·EXP007은 2–4대) → 반응조 문제라기보다 측정 시스템 단위 중단으로 보임
- **실시간 환산**: 재생하면 IndPenSim run 1개는 12분마다 1건, 효모 1대는 30초마다 1건(분당 2건). 반응조 수십 대를 동시에 재생하고 배속을 올려서 부하 조절 가능

---

## 3. 품질 규칙

| 규칙 | 대상 | 어기면 |
| --- | --- | --- |
| 원본 행의 컬럼 수가 헤더(IndPenSim은 2,237)와 같아야 함 | 원본 행 | **실패**: `_failed/`로 분리 (`parse:column_count`) |
| 숫자 필드는 숫자로 변환되어야 함 | 원본 행 | **실패** (`parse:value`) |
| 필수 필드 `process_time_h`, `temperature_c`, `ph`, `agitation_rpm`이 있어야 함 | 레코드 | **실패** (`missing:<필드>`) |
| 용존산소(`do_mg_l` 또는 `do_pct_air_sat`) 중 하나는 있어야 함 | 레코드 | **실패** (`missing:dissolved_oxygen`) |
| `0 ≤ ph ≤ 14` | 레코드 | **실패** (`range:ph_not_0_14`) |
| `0 ≤ temperature_c ≤ 100` | 레코드 | **실패** (`range:temperature_c_not_0_100`) |
| `process_time_h ≥ 0`, `agitation_rpm ≥ 0` | 레코드 | **실패** |
| `0 ≤ do_pct_air_sat ≤ 100` | 효모 | **저장 + 플래그** `do_pct_out_of_0_100` |
| `do_mg_l ≥ 0` | IndPenSim | **저장 + 플래그** `do_mg_l_negative` |

- 물리적으로 불가능한 값 → 실패로 분리
- 센서 특성상 나올 수 있는 값 → 저장하고 플래그만 붙임. 버리면 정보가 사라져서(예: 산소 고갈) 다음 단계에서 판단

**이번 수집 결과**
- 실패 0건
- 플래그 7,412건, 모두 효모의 `do_pct_out_of_0_100`
  - 예: `YST-EXP010-R01`은 25.6–35.0 h 동안 −1.0 ~ −0.49 %로 찍힘. 산소가 바닥난 상태에서 센서 영점이 0 아래로 내려간 걸로 보임
  - 배양 시작 직후 몇 행은 100을 살짝 넘기도 함 (최대 101.4 %)

- 일부러 망가뜨린 입력으로 실패 경로 확인함 → 넣은 오류 4종 모두 사유별로 분리됨
- 파일 자체를 못 읽는 경우(필수 컬럼 누락, 권한 오류)는 run 단위로 실패 처리하고 다음 실행 때 다시 시도 (README "에러 처리" 참고)

**실제 값 범위 (참고, 이상 탐지 기준값의 출발점)**

| 필드 | IndPenSim | 효모 |
| --- | --- | --- |
| `temperature_c` | 23.69 – 29.03 | 19.54 – 37.19 |
| `ph` | 5.40 – 6.77 | 3.59 – 6.57 |
| 용존산소 | 1.0 – 16.5 mg/L | −1.07 – 101.4 % |
| `agitation_rpm` | 100 (고정) | 0 – 400 |
| `aeration_l_h` | 20 – 75 | 없음 |

---

## 4. 이상 라벨 (IndPenSim)

결함 정보는 세 군데에 있음.

| 위치 | 단위 | 내용 |
| --- | --- | --- |
| `Fault reference` (데이터 31번 칸) → `label.fault_ref` | 행 | 0/1. 91–100번 배치에만 1이 있음 (배치당 행의 6–18%) |
| `Fault flag` (데이터 36번 칸) | 배치 | 91–100번 배치 전체가 1 |
| `100_Batches_IndPenSim_Statistics.csv` | 배치 | 결함 여부 + 페니실린 수확량 |

**결함 종류 라벨은 따로 없음.** 대신 결함 구간이 4가지 패턴으로 반복돼서, 패턴마다 정상 배치(1–30번)랑 가장 크게 달라지는 센서를 보고 종류를 추정함. 아래 이름은 데이터 기반 추정이고 **논문 원문과는 아직 미확인**.

| 추정 결함 | 배치 | 결함 구간 (h) | 가장 크게 벗어난 값 |
| --- | --- | --- | --- |
| 당 공급 중단 | 91, 95, 97 | 20–30, 76–92, 200–214 | `sugar_feed_l_h` 급감 → OUR·배기 O₂/CO₂ 변화 |
| pH 제어 이상 | 92, 98 | 80–84, 140–160 | `ph` 하락, `base_flow_l_h` 감소 |
| 냉각 이상 | 93, 96 | 70–90 | `temperature_c` 상승 |
| 통기 중단 | 94, 99, 100 | 20–24, 100–110 | `aeration_l_h` 급감 → 기질 축적, 배기 CO₂ 변화 |

효모 데이터는 결함 라벨 없음. 3차시 이후 위 4가지 패턴을 효모 스트림에 인위적으로 넣어서 스케일이 달라도 알람이 잘 동작하는지 확인해 볼 예정.

---

## 5. 변환 흐름 (원본 → 저장)

**IndPenSim**
1. 헤더 말고 **컬럼 위치로** 읽음. 원본 헤더(2,239칸)가 데이터(2,237칸)보다 2칸 많아서 33번 칸부터 어긋나 있음. 공정 센서 0–32번은 위치가 맞음
2. 배치 번호(데이터 35번 칸)가 바뀌는 지점에서 run 분리
3. 온도 K → °C 변환 (−273.15)
4. 라만 2,200칸은 제외. 오프라인 값은 NaN이면 안 넣음
5. `o2_offgas_frac`: 헤더엔 %라고 돼 있는데 값이 0.13–0.23이라 비율로 해석해서 이름 변경
6. `control_strategy`는 배치 번호로 생성. 데이터 32번 칸(작업자 제어 여부)만으로는 APC 배치(61–90) 구분이 안 됨

**효모**
1. 파일 1개 = run 1개. 파일명에서 실험 번호, 균주, 스케일, 반응조 번호 추출
2. 원본 컬럼명을 snake_case로 변경. 정전용량 17개 컬럼은 주파수 배열 + 값 배열로 묶음
3. 소포제는 스케일마다 원본 형식이 달라서(bool / 누적 mL) 필드 나눠서 그대로 둠

**공통**
- 수집기가 `source`, `run_id`, `seq`, `organism`, `product`, `scale_class`, `nominal_volume_l`, `ingest_time`, `quality_flags`를 붙임
- 실시간 재생용 `event_time`은 저장 단계에선 안 만듦. 3차시 Producer가 재생 시작 시각 + `process_time_h`로 붙일 예정

---

## 6. 출처·보안·보관

| 항목 | IndPenSim | 효모 |
| --- | --- | --- |
| 출처 | Mendeley Data, DOI [10.17632/pdnjz7zz5x](https://data.mendeley.com/datasets/pdnjz7zz5x/1) | Zenodo, DOI [10.5281/zenodo.19690248](https://zenodo.org/records/19690248) |
| 이용 조건 | CC BY 4.0 (Mendeley API로 확인) | CC BY 4.0 (Zenodo API로 확인) |
| 인용 | Goldrick et al. (2015) J. Biotechnol. 193:70–82; Goldrick et al. (2019) Comput. Chem. Eng. 130 | 관련 논문: [doi:10.20944/preprints202611.0120.v1](https://doi.org/10.20944/preprints202611.0120.v1) |
| 개인정보 | 없음 (시뮬레이션 데이터) | 없음 (공정 센서값만, 작업자 정보 없음) |
| 민감한 값 | 없음. 공개 데이터라 영업비밀 해당 없음 | 없음 |

- **보관**: 원본(`data/raw/`, 약 3 GB), 수집 결과(`data/collected/`, 약 740 MB)는 로컬에만 둠. `.gitignore`로 레포에서 제외하고 레포에는 샘플(`samples/`)만 올림
- **보관 기간**: 원본은 언제든 다시 받을 수 있는 공개 데이터라 프로젝트 기간(8차시) 동안만 보관. 수집 결과도 원본에서 다시 만들 수 있어서 따로 기한 없음. 실제 운영이면 원시 측정값 보관 기간은 GMP 등 규정을 따라야 하는데, 이 프로젝트엔 해당 없음
- **비밀값**: 지금은 비밀키 쓰는 곳 없음. 나중에 DB 비밀번호 등은 `.env`에 두고 레포에서 제외할 예정
