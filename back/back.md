# Backend 상세 설계서 — 플랜에이블 (Planable) FastAPI Server

본 문서는 `2026-farmthon`의 **백엔드 계층(`back/`)**을 다른 개발자 또는 AI 코딩 에이전트가 즉시 구현할 수 있도록 작성된 상세 설계서입니다.  
스마트폰 친화적 웹앱(`front/`)과 LangGraph 온톨로지 에이전트(`agent/`)를 연결하는 REST + SSE(Server-Sent Events) API 서버를 **FastAPI** 기반으로 구축합니다.

## 1. 기술 스택 및 아키텍처 원칙

- **Framework**: Python 3.11+, FastAPI, Uvicorn (ASGI 비동기)
- **Validation**: Pydantic v2 (`BaseModel`, 엄격한 요청/응답 스키마)
- **Database**: SQLite + `SQLAlchemy 2.0 (async)` + `aiosqlite` (세션·이용계획서 영속 저장; 추후 PostgreSQL로 `DATABASE_URL`만 변경해 무중단 전환 가능)
- **AI Orchestration**: `agent/graph.py`의 컴파일된 LangGraph 앱을 서버 `lifespan`에서 1회 초기화하여 싱글톤으로 주입
- **Observability**: 모든 에이전트 호출에 `session_id` 기반 `thread_id`와 LangSmith `tags`/`metadata`를 주입해 동적 그래프 추적 보장

## 2. 디렉터리 구조 (`back/`)

```text
back/
├── back.md                   # 본 설계서
├── main.py                   # FastAPI 앱 진입점, CORS, lifespan(온톨로지/그래프 프리로드)
├── config.py                 # Pydantic Settings (.env 로드)
├── database.py               # Async SQLAlchemy 엔진 및 세션 의존성
├── models/
│   ├── __init__.py
│   └── session.py            # PlanSession, ChatMessage, FinalPlan ORM 테이블
├── schemas/
│   ├── __init__.py
│   ├── profile.py            # Step 01 이용자 정보·바우처·예산 스키마
│   ├── vision.py             # Step 02 비전 대화 요청/응답 스키마
│   ├── plan.py               # Step 03~06 후보·조합·시뮬레이션·확정 계획서 스키마
│   └── ontology.py           # 온톨로지 메타 조회(지역/장애유형/바우처 기준표) 스키마
├── routers/
│   ├── __init__.py
│   ├── meta.py               # /api/v1/meta/* (시군구 269, 장애유형 17, 바우처 기준표)
│   ├── sessions.py           # /api/v1/sessions/* (세션 생성·Step 01 저장·조회)
│   ├── agent.py              # /api/v1/agent/* (Step 02~06 LangGraph 호출 & SSE 스트리밍)
│   └── plans.py              # /api/v1/plans/* (최종 계획서 저장·공유 링크·텍스트 내보내기)
├── services/
│   ├── __init__.py
│   ├── voucher_calc.py       # 4대 바우처 자격 필터링 & 개인예산 전환 한도 서버 측 검증 계산기
│   └── agent_runner.py       # LangGraph 실행 래퍼 (LangSmith config 주입 + 에러 핸들링)
└── requirements.txt          # FastAPI, SQLAlchemy, aiosqlite, LangGraph, OpenAI, rdflib 등
```

## 3. 데이터베이스 스키마 (`back/models/session.py`)

모바일 웹앱 사용자가 새로고침하거나 나중에 다시 들어와도 작성 중이던 모의계획이 유지되도록 세션 단위로 저장합니다.

| 테이블 | 주요 컬럼 | 설명 |
| :--- | :--- | :--- |
| `plan_sessions` | `id` (UUID PK), `writer_role`, `birth_date`, `sigungu_code`, `welfare_center`, `primary_disability`, `secondary_disabilities_json`, `severity`, `income_bracket`, `budget_json`, `ontology_context_json`, `candidates_json`, `plans_json`, `active_plan_index`, `status` (`draft`\|`confirmed`), `created_at`, `updated_at` | 이용자별 모의계획 전체 상태 스냅샷 |
| `chat_messages` | `id` (PK), `session_id` (FK), `step` (`vision`\|`simulation`), `role` (`user`\|`assistant`), `content`, `metadata_json`, `created_at` | Step 02 비전 인터뷰 및 Step 05 AI 수정 요청 대화 이력 |
| `shared_plans` | `share_code` (신규 16자리 난수 PK), `session_id` (FK), `plan_snapshot_json`, `expires_at`, `created_at` | 계획 항목과 금액만 담은 읽기 전용 스냅샷 |

## 4. 핵심 REST & SSE API 명세 (`/api/v1`)

### 4.1 메타데이터 및 온톨로지 정적 조회 (`routers/meta.py`)

프론트엔드 드롭다운과 실시간 검증을 위해 `data/final_ontology.ttl`에서 파싱한 기준 데이터를 제공합니다.

| Method | Endpoint | 설명 | 주요 응답 필드 |
| :--- | :--- | :--- | :--- |
| `GET` | `/api/v1/meta/regions` | 전국 269개 시군구 목록 (시/도별 그룹핑, `?sido=서울특별시` 필터) | `sigungu_code`, `sido`, `sigungu`, `is_pilot_2026` (R1), `infra_gap_grade` (R2/R3), `livability_index` |
| `GET` | `/api/v1/meta/disabilities` | 법정 장애유형 목록 (D01~D15, D99 + 췌장장애) | `code`, `korean_name`, `major_category`, `is_nhis_coverage_gap` (R7), `nhis_count`, `kead_count`, `mohw_count` |
| `GET` | `/api/v1/meta/vouchers` | 4대 바우처 기준표 (활동지원 1~15구간 금액표, 주간활동 기본/확장, 방과후, 발달재활 가~마형) | 나이/장애유형별 자격 조건, 월 기준 금액, 안내 경고 문구 |
| `GET` | `/api/v1/meta/regions/{sigungu_code}/pois` | 특정 시군구의 무장애 POI 클러스터 4종 상세 조회 | `place_type`, `total_places`, `with_disabled_toilet`, `with_disabled_parking`, `with_elevator`, `with_wheelchair_access` |

### 4.2 세션 및 Step 01 이용자 정보·예산 (`routers/sessions.py`)

| Method | Endpoint | 설명 |
| :--- | :--- | :--- |
| `POST` | `/api/v1/sessions` | 새 세션 생성 및 서명된 HttpOnly 쿠키 발급 (`session_id`는 인증 수단 아님) |
| `GET` | `/api/v1/sessions/current` | 같은 브라우저의 쿠키로 저장된 세션 복원 |
| `GET` | `/api/v1/sessions/{session_id}` | 일치하는 쿠키로만 해당 세션 조회 |
| `PUT` | `/api/v1/sessions/{session_id}/profile` | **Step 01-A 저장** + `agent`의 `validate_profile` 노드 실행 → 시범지역(R1), 지역 등급(R2/R3), 무장애 POI, 건보 사각지대(R7) 진단 결과 반환 |
| `PUT` | `/api/v1/sessions/{session_id}/budget` | **Step 01-B 저장** + 서버 측 바우처 자격·전환 한도(월 전환액, N개월 총 한도, 22시간 차감 경고) 검증 후 저장 |

### 4.3 LangGraph AI 에이전트 엔드포인트 (`routers/agent.py`)

| Method | Endpoint | 단계 | 설명 |
| :--- | :--- | :---: | :--- |
| `POST` | `/api/v1/agent/{session_id}/vision/chat` | **Step 02** | 비전 대화 1턴 전송. **SSE 스트리밍(`text/event-stream`)** 지원 (`event: token`, `event: state`, `event: done`). 응답에 `turn_count`, `vision_summary`, `ready_for_candidates` 포함 |
| `POST` | `/api/v1/agent/{session_id}/candidates/recommend` | **Step 03** | `ontology_enricher → candidate_recommender` 실행. SSE로 진행 단계(`이야기 내용 살펴보기` → `온톨로지 조회` → `후보 정리하기`) 전송 후 최종 후보 카드 배열 반환 |
| `POST` | `/api/v1/agent/{session_id}/plans/compose` | **Step 04** | Body: `{"selected_candidate_ids": [...]}`. `plan_composer → budget_guard` 실행. 3가지 조합(균형/핵심중심/가볍게 60%) 반환 |
| `POST` | `/api/v1/agent/{session_id}/plans/modify` | **Step 05** | Body: `{"active_plan_index": 0, "request": "커피 모임을 두 번 더 하고 싶어요", "current_counts": [...]}`. `plan_modifier → budget_guard` 실행해 수정된 횟수·예산 잔액·AI 설명 반환 |
| `POST` | `/api/v1/agent/{session_id}/plans/finalize` | **Step 06** | Body: `{"active_plan_index": 0, "final_counts": [...]}`. `policy_grounder` 실행 → 규정 체크리스트(R4 검수, R6 사전승인, R7 사각지대 안내) + 정책 원문 출처가 포함된 최종 모의 이용계획서 확정 및 `share_code` 발급 |
| `GET` | `/api/v1/agent/graph-mermaid` | 디버그 | LangGraph 구조 Mermaid 문자열 반환 (개발/발표 확인용) |

### 4.4 공유 및 내보내기 (`routers/plans.py`)

| Method | Endpoint | 설명 |
| :--- | :--- | :--- |
| `GET` | `/api/v1/plans/shared/{share_code}` | 계획 항목과 금액만 조회. 생년월일, 지역, 대화 및 개인별 체크리스트 제외. 다시 확정하면 기존 스냅샷과 별도 링크 발급 |
| `GET` | `/api/v1/plans/{session_id}/export-text` | 작성자 쿠키가 있어야 조회하는 민감정보 포함 텍스트. 이메일·카카오톡 버튼은 이 텍스트 대신 공유 링크만 사용 |

## 5. 서버 측 바우처 및 예산 검증 로직 (`services/voucher_calc.py`)

`docs/planable.html`에 정의된 공식 도메인 규칙을 프론트에만 두지 않고 백엔드에서도 동일하게 검증합니다.

1. **나이·장애유형별 바우처 자격 필터링**
   - `활동지원`: 만 6세 이상 ~ 만 65세 미만(또는 65세 도래자 예외 안내), 1~15구간 금액표 적용 (15구간은 1,040,000원 / 1,004,000원 출처 차이 경고 반환).
   - `주간활동`: 만 18세 이상 발달장애(지적 D13 / 자폐성 D14). 기본형(월 132시간) / 확장형(월 176시간 — 활동지원과 동시 선택 시 *"활동지원 22시간 차감"* 경고 반환).
   - `방과후활동`: 만 6세 이상 ~ 만 18세 미만 발달장애(월 66시간).
   - `발달재활`: 만 18세 미만 뇌병변·지적·자폐·시각·청각·언어장애 (다/가/나/라/마 소득유형별 지원금).
2. **개인예산 전환 한도 계산**
   - `monthly_limit = floor(monthly_voucher_total * (conversion_ratio / 100))`
   - 같은 바우처는 한 번만 집계하며, 자격 미충족 또는 확인 불가 항목의 금액은 제외합니다.
   - `total_limit = monthly_limit * months`. 명시적으로 입력한 희망 예산은 `0`을 포함해 이 한도를 넘을 수 없습니다.
   - `remaining_budget = target_budget - sum(item.unit_price * item.count)`
   - Step 05에서 `remaining_budget < 0`이면 Step 06 확정 API(`/finalize`)가 `422 Unprocessable Entity`와 초과 금액을 반환해 무결성을 보장합니다.

## 6. 에러 처리 및 보안 규칙

- **표준 에러 포맷**: `{"error_code": "BUDGET_EXCEEDED", "message": "예산을 50,000원 초과했습니다.", "detail": {...}}`
- **자격 증명 및 보관**: 운영 쿠키는 Secure·HttpOnly·SameSite=Strict를 사용합니다. 세션과 공유 링크는 작성 시작부터 최대 30일 뒤 만료되며 만료 데이터는 주기적으로 정리합니다. 시연 배포는 외부 LLM·추적을 사용하지 않습니다.
- **엑세스 제어**: 운영에서는 CORS를 끄고 허용된 호스트와 동일 출처의 변경 요청만 처리합니다. 프록시와 API에서 요청 제한을 적용하고 API 응답은 캐시하지 않습니다.
- **헬스체크**: 운영 `GET /health`는 프록시 외부에 노출하지 않으며, 내부에 준비 상태(`200` 또는 `503`)만 반환합니다.
