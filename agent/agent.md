# Agent 상세 설계서 — 플랜에이블 (Planable) LangGraph Neuro-Symbolic Agent

본 문서는 `2026-farmthon`의 **AI 에이전트 계층(`agent/`)**을 다른 개발자 또는 AI 코딩 에이전트가 한 번에 이해하고 즉시 구현할 수 있도록 작성된 상세 설계서입니다.  
기획 원형(`docs/planable.html`)의 6단계 개인예산 모의계획 플로우에 **`data/final_ontology.ttl`(W3C OWL 2 DL)**과 **`data/final_policy_chunks.jsonl`(정책 RAG 1,628청크)**를 결합하고, **OpenRouter** LLM 호출 및 **LangSmith 동적 그래프 추적**을 완벽히 지원하도록 설계합니다.

## 1. 아키텍처 목표 및 핵심 원칙

1. **Neuro-Symbolic 검증 구조 (환각 0% 목표)**
   - LLM이 지자체 시범사업 여부, 바우처 금액, 보조기기 자격, 검수·사전승인 규정을 임의로 생성하지 않습니다.
   - 모든 정형 사실과 자격 검증은 `data/final_ontology.ttl` (18개 클래스, HermiT 8종 추론 규칙, 3,181개 개체, 3,265개 엣지) 조회 결과에 근거합니다.
   - 모든 법령·지침 설명과 예외 규정은 `data/final_policy_chunks.jsonl` (1,628건) 검색 결과를 인용합니다.
2. **OpenRouter 통합 LLM 게이트웨이**
   - 모든 LLM 호출은 `.env`의 `OPENROUTER_API_KEY`와 `OPENROUTER_BASE_URL=https://openrouter.ai/api/v1`을 통해 단일 게이트웨이로 통일합니다.
3. **LangSmith 동적 그래프 시각화 최적화**
   - LangGraph의 `StateGraph` 노드, 조건부 분기(`conditional_edges`), `ToolNode`, 체크포인터(`MemorySaver` / `SqliteSaver`)를 명확히 분리해 **LangSmith Trace Tree 및 Graph View**에서 실시간 실행 경로·토큰·지연시간·상태 변화가 한눈에 보이도록 구성합니다.

## 2. 디렉터리 구조 (`agent/`)

```text
agent/
├── agent.md                      # 본 설계서
├── __init__.py
├── config.py                     # .env 로드, OpenRouter LLM 팩토리, LangSmith 설정 검증
├── state.py                      # PlanableAgentState (TypedDict + Pydantic 스키마)
├── ontology_store.py             # data/final_ontology.ttl & final_policy_chunks.jsonl 싱글톤 로더
├── tools.py                      # LangGraph ToolNode용 @tool 6종 + 개인예산 계산 검증 툴
├── prompts.py                    # 노드별 한국어 시스템 프롬프트 (쉬운 말·접근성 톤앤매너)
├── nodes/
│   ├── __init__.py
│   ├── profile_validator.py      # 이용자 지역·장애·바우처 온톨로지 검증 노드
│   ├── vision_interviewer.py     # Step 02 멀티턴 비전 인터뷰 노드
│   ├── candidate_recommender.py  # Step 03 온톨로지+RAG 기반 활동·기기·서비스 후보 생성 노드
│   ├── plan_composer.py          # Step 04 예산 내 3가지 조합(균형/핵심중심/가볍게 60%) 생성 노드
│   ├── plan_modifier.py          # Step 05 자연어 수정 요청 반영 + 예산/규정 재검증 노드
│   └── policy_grounder.py        # Step 06 최종 계획서 규정 체크리스트·RAG 근거 부착 노드
├── graph.py                      # 메인 LangGraph StateGraph 조립 + Checkpointer 컴파일
└── langgraph.json                # LangGraph Studio / CLI 실행용 설정 파일 (선택)
```

## 3. OpenRouter & LangSmith 연동 규격

### 3.1 OpenRouter LLM 클라이언트 구현 (`agent/config.py`)

사용자가 제공한 OpenRouter 호출 방식(`base_url="https://openrouter.ai/api/v1"`, `OPENROUTER_API_KEY`)을 LangGraph/LangChain 표준 `ChatOpenAI`와 호환되도록 래핑합니다. (단독 테스트용 `openai.OpenAI` 헬퍼도 함께 제공)

```python
import os
from dotenv import load_dotenv
from langchain_openai import ChatOpenAI

load_dotenv()

def get_openrouter_llm(
    model: str | None = None,
    temperature: float = 0.2,
    streaming: bool = True,
) -> ChatOpenAI:
    api_key = os.environ["OPENROUTER_API_KEY"]
    base_url = os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")
    model_id = model or os.getenv("OPENROUTER_MODEL", "openai/gpt-4o-mini")

    return ChatOpenAI(
        model=model_id,
        api_key=api_key,
        base_url=base_url,
        temperature=temperature,
        streaming=streaming,
        default_headers={
            "HTTP-Referer": os.getenv("OPENROUTER_SITE_URL", "http://localhost:5173"),
            "X-Title": os.getenv("OPENROUTER_APP_NAME", "Planable-2026-Farmthon"),
        },
    )
```

- **Structured Output 강제**: 후보 리스트(Step 03), 3가지 계획 조합(Step 04), 자연어 횟수 수정(Step 05) 노드는 반드시 `llm.with_structured_output(PydanticSchema)`를 사용해 JSON 파싱 오류를 원천 차단합니다.

### 3.2 LangSmith 동적 그래프 추적 규격

LangSmith에서 그래프의 동적 실행 흐름(분기, 재시도, 툴 호출, 세션별 멀티턴 이력)을 선명하게 보려면 아래 4가지를 반드시 구현합니다.

1. **환경변수 자동 활성화**: `.env`의 `LANGSMITH_TRACING=true`, `LANGSMITH_API_KEY`, `LANGSMITH_PROJECT=2026-farmthon-planable`를 앱 부팅 시 `load_dotenv()`로 가장 먼저 로드합니다.
2. **RunnableConfig 메타데이터 주입**: 백엔드가 그래프를 `ainvoke` 또는 `astream_events(version="v2")`로 호출할 때 매 요청마다 아래 `config`를 전달합니다.
   ```python
   config = {
       "configurable": {"thread_id": session_id},
       "run_name": f"planable_{intent_stage}",          # 예: planable_vision_chat, planable_compose_plans
       "tags": ["planable", intent_stage, disability_code or "unknown"],
       "metadata": {
           "session_id": session_id,
           "sigungu_code": sigungu_code,
           "disability_code": disability_code,
           "model": os.getenv("OPENROUTER_MODEL"),
       },
   }
   ```
3. **명시적 노드 이름 & 조건부 엣지 이름 부여**: 익명 람다 대신 명명된 라우팅 함수(`route_by_stage`, `route_budget_check`)를 사용해 LangSmith Graph View에서 노드 간 전이가 명확히 라벨링되게 합니다.
4. **시각화 PNG/Mermaid 내보내기 엔드포인트 지원**: `graph.get_graph().draw_mermaid()`를 백엔드 디버그 API(`/api/v1/agent/graph-mermaid`)로 노출해 프론트나 발표 자료에서도 그래프 구조를 확인할 수 있게 합니다.

## 4. 온톨로지 & 정책 RAG 데이터 자산 매핑 (`data/`)

`data/final_ontology_tools.py`의 검증된 파서와 6개 조회 함수를 `agent/ontology_store.py` 및 `agent/tools.py`로 승격해 사용합니다.

| 데이터 파일 | 포함 규모 | 에이전트 활용처 |
| :--- | :--- | :--- |
| `data/final_ontology.ttl` | 18개 클래스, 3,181개 개체, 3,265개 엣지 | 시군구 시범지역(R1)·등급(R2/R3), 장애유형별 보조기기(1,015)·복지서비스(801), 무장애 POI 클러스터(1,060), 건보 규칙(16) |
| `data/final_ontology_schema.ttl` | TBox 스키마 전용 | 에이전트 시스템 프롬프트에 도메인 클래스·관계 정의 주입 |
| `data/final_policy_chunks.jsonl` | 정책·지침 원문 1,628청크 | 개인예산제 FAQ, 활동지원·주간활동·보조기기 지급기준 원문 근거 인용 |

### HermiT 8종 추론 규칙의 에이전트 반영 매핑

| 규칙 ID | OWL 정의 클래스 | 건수 | 플랜에이블 UI/에이전트 액션 |
| :--- | :--- | :---: | :--- |
| **R1** | `PersonalBudgetPilotRegion` | 38개 시군구 | Step 01 지역 선택 시 **"2026 개인예산제 시범지역"** 초록 배지 표시 (비시범지역은 모의체험 안내 배너) |
| **R2** | `HighLivabilityRegion` | 75개 시군구 | 지역 인프라 우수(A등급) 요약 및 무장애 시설 추천 |
| **R3** | `ModerateGapRegion` | 25개 시군구 | 인프라 개선 필요(C등급) 지역 → 이동지원/비대면·방문형 활동 우선 추천 |
| **R4** | `InspectionRequiredDevice` | 348개 기기 | 후보 카드 및 최종 계획서에 **"구입 후 전문의 검수확인서 필수"** 경고 태그 부착 |
| **R5** | `LowIncomeZeroCopayDevice` | 1,015개 기기 | 기초수급/차상위 이용자에게 **"본인부담 0원 지원 가능"** 우선 추천 |
| **R6** | `HighCostPreApprovalDevice` | 274개 기기 | 건보 100만원 이상 기기에 **"구입 전 건보공단 사전승인 필수"** 경고 태그 부착 |
| **R7** | `CoverageGapDisabilityType` | 4개 장애유형 | 시각(D03)·언어(D05)·지적(D13)·자폐성(D14) 이용자에게 **"건보 급여 사각지대 → 고용공단·복지부 교부 채널 우선 활용"** 알림 카드 자동 노출 |
| **R8** | `PilotRegionBeneficiary` | 복합 추론 | 시범지역 거주 + 수급 바우처 보유 이용자 자동 판별 및 신청 절차 안내 |

## 5. LangGraph 상태 스키마 (`agent/state.py`)

```python
from typing import Annotated, Any, Dict, List, Literal, Optional, TypedDict
from langgraph.graph.message import add_messages

class UserProfile(TypedDict, total=False):
    writer_role: str                 # 본인 | 가족·보호자 | 후견인 | 사회복지사 등
    birth_date: str                  # YYYY-MM-DD
    age: int
    sido: str                        # 예: 서울특별시
    sigungu: str                     # 예: 관악구
    sigungu_code: str                # 5자리 코드 (온톨로지 매칭)
    welfare_center: str              # 이용 중인 복지관
    primary_disability: str          # D01~D15, D99
    secondary_disabilities: List[str]
    severity: Literal["중증", "경증"]
    income_bracket: Literal["basic_livelihood", "near_poverty", "general"]

class BudgetConfig(TypedDict, total=False):
    vouchers: List[Dict[str, Any]]   # 선택 바우처 목록(활동지원/주간활동/방과후/발달재활 + 구간/금액)
    monthly_voucher_total: int       # 월 바우처 합계(원)
    conversion_ratio: int            # 개인예산 전환 비율(기본 20%)
    months: int                      # 계획 기간(개월, 기본 3/6/12)
    monthly_limit: int               # 한 달 전환액
    total_limit: int                 # N개월 총 한도
    target_budget: int               # 이용자 희망 사용 예산

class PlanableAgentState(TypedDict, total=False):
    # 제어 파라미터
    session_id: str
    stage: Literal[
        "validate_profile",
        "vision_chat",
        "recommend_candidates",
        "compose_plans",
        "modify_plan",
        "finalize_plan",
    ]
    messages: Annotated[List[Any], add_messages]

    # 도메인 상태
    profile: UserProfile
    budget: BudgetConfig
    vision_turn_count: int
    vision_summary: Dict[str, Any]         # 추출된 꿈/목표/관심키워드/선호활동

    # 온톨로지 & RAG 근거 (비휘발 캐시)
    ontology_context: Dict[str, Any]       # 지역·R1~R8 경고·기기·서비스·POI 결과
    policy_citations: List[Dict[str, Any]] # 검색된 정책 원문 청크 + 출처(파일명, 페이지)

    # 산출물 상태
    candidates: List[Dict[str, Any]]       # Step 03 추천 후보 카드 목록
    selected_candidate_ids: List[str]      # 이용자 선택 후보 ID
    plans: List[Dict[str, Any]]            # Step 04 3가지 조합(균형/핵심중심/가볍게 60%)
    active_plan_index: int                 # 선택된 조합 인덱스 (0, 1, 2)
    modification_request: str              # Step 05 자연어 수정 요청
    budget_valid: bool                     # 예산 초과 여부 검증 플래그
    budget_overflow_amount: int            # 초과 금액(원)

    # 최종 응답
    assistant_reply: str
    warnings: List[Dict[str, str]]         # R4/R6/R7/바우처 중복 차감 등 경고 배지 리스트
```

## 6. 그래프 토폴로지 및 동적 분기 설계 (`agent/graph.py`)

하나의 통합 `StateGraph(PlanableAgentState)`를 `stage` 기준으로 라우팅하여, **LangSmith에서 단일 세션(`thread_id`)의 1단계→6단계 전체 여정이 하나의 연결된 스레드/그래프로 추적**되도록 설계합니다.

```mermaid
flowchart TD
    START([START]) --> ROUTER{route_by_stage}
    ROUTER -->|validate_profile| N1[profile_validator]
    ROUTER -->|vision_chat| N2[vision_interviewer]
    ROUTER -->|recommend_candidates| N3[ontology_enricher]
    ROUTER -->|compose_plans| N5[plan_composer]
    ROUTER -->|modify_plan| N6[plan_modifier]
    ROUTER -->|finalize_plan| N8[policy_grounder]

    N1 --> END([END])
    N2 --> END
    N3 --> N4[candidate_recommender]
    N4 --> END
    N5 --> N7{budget_guard}
    N6 --> N7
    N7 -->|예산 초과 & 재시도 < 2| N5
    N7 -->|예산 정상 또는 경고 반환| END
    N8 --> END
```

### 노드별 상세 책임

1. **`profile_validator` (Step 01 검증)**
   - `lookup_region_profile` + `check_coverage_gap` 툴 호출.
   - 지역 시범사업 여부(R1), 거주적합도(R2/R3), 무장애 POI 현황, 장애유형 건보 사각지대 여부(R7)를 `ontology_context`에 저장.
   - 주간활동 확장형 + 활동지원 동시 선택 시 *"활동지원 22시간 차감"* 경고, 활동지원 15구간 선택 시 *"공식 출처 간 금액 차이 확인 필요"* 경고를 `warnings`에 추가.
2. **`vision_interviewer` (Step 02 비전 인터뷰)**
   - OpenRouter LLM으로 따뜻한 쉬운 말(Easy-Read) 톤의 4~5턴 인터뷰 진행.
   - 1턴: 하고 싶은 일 / 2턴: 그 일을 하는 하루 모습 / 3턴: 지금 필요한 것(교육·기기·이동 등) / 4턴: 함께하고 싶은 사람 / 5턴: 요약 확인 및 후보 찾기 유도.
   - 매 턴 종료 시 `vision_summary`에 관심 키워드(예: 바리스타, 이동지원, 컴퓨터, 운동 등)를 구조화 추출.
3. **`ontology_enricher` → `candidate_recommender` (Step 03 후보 추천)**
   - `ontology_enricher`가 `search_assistive_devices`, `search_welfare_services`, `search_policy_chunks`를 병렬 조회.
   - `candidate_recommender`가 비전 대화 키워드 + 온톨로지 실측 데이터(보조기기·복지서비스·지역 활동)를 조합해 **6~10개의 맞춤 활동/기기/서비스 후보 카드** 생성.
   - 각 카드에 `source_type` (`activity` | `assistive_device` | `welfare_service`), `unit_price`, `ontology_badges` (`R4 검수필수`, `R5 저소득 0원`, `R6 사전승인`, `이야기와 관련`), `policy_citation` 포함.
4. **`plan_composer` + `budget_guard` (Step 04 3가지 조합 생성 & 예산 검증 루프)**
   - 이용자가 선택한 후보(`selected_candidate_ids`)와 `budget.target_budget`을 바탕으로 **정확히 3가지 조합** 생성:
     - 조합 1: **골고루 균형 있게** (선택 항목 균등 배분, 예산 85~95% 활용)
     - 조합 2: **[1순위 활동] 중심** (핵심 항목 집중 배분, 나머지 보조)
     - 조합 3: **가볍게 시작하기** (예산 60% 이내 사용, 여유 예산 확보)
   - `budget_guard` 조건부 엣지: 각 조합의 `sum(unit_price * count) <= target_budget` 검증. 초과 시 최대 1회 자동 재조정 루프를 돌아 LangSmith에서 **동적 루프(Self-Correction)**가 시각화되도록 구현.
5. **`plan_modifier` (Step 05 자연어 시뮬레이션 수정)**
   - 예: *"커피 모임을 두 번 더 하고 싶어요"*, *"전동휠체어 대신 이동지원 횟수를 늘려줘"*
   - 현재 `plans[active_plan_index]`의 항목별 `count` 또는 항목 구성을 Structured Output으로 수정하고, `budget_guard`로 예산 초과 여부(`left < 0`)와 규정 준수를 즉시 반환.
6. **`policy_grounder` (Step 06 최종 계획서 규정·근거 부착)**
   - 확정된 조합에 포함된 보조기기·서비스의 `BenefitRule`(16종)과 `final_policy_chunks.jsonl` 원문 출처(문서명 + 페이지 번호)를 최종 계획서 체크리스트로 묶어 반환.

## 7. 구현 체크리스트 (다른 AI/개발자용)

- [ ] `agent/config.py`: `OPENROUTER_API_KEY` 누락 시 명확한 에러 메시지 출력, `LANGSMITH_TRACING` 활성화 확인.
- [ ] `agent/ontology_store.py`: FastAPI `lifespan` 부팅 시 1회만 로드(메모리 캐시, 요청당 재파싱 금지).
- [ ] `agent/graph.py`: `MemorySaver()` 기본 탑재 (운영 전환 시 `langgraph-checkpoint-sqlite`로 교체 가능).
- [ ] 단위 테스트: `pytest`로 (1) 제주시 지체장애 기초수급자 R1·R4·R5·R6 경로, (2) 김해시 시각장애 차상위 R7 사각지대 경고 경로, (3) 예산 초과 시 `budget_guard` 재조정 경로 3종 검증.
