# Farmington Final Ontology — LangGraph 개발 패키지 (`final_*`)

개발 프로젝트로 바로 가져가서 쓸 수 있도록 **`final_` 접두사가 붙은 파일만** 정리해 둔 패키지입니다.

## 개발용 파일 목록 (7개)

| 파일명 | 역할 | 규모 / 비고 |
| :--- | :--- | :--- |
| `final_ontology.ttl` | 최종 W3C OWL 2 DL 온톨로지 (TBox + ABox) | 18개 클래스(HermiT 8종), 3,181개 개체, 3,265개 엣지 |
| `final_ontology_schema.ttl` | 스키마 전용 OWL 2 TBox | LLM 시스템 프롬프트/스키마 참조용 |
| `final_policy_chunks.jsonl` | 정책·법령 원문 RAG 청크 | 1,628건 (JSONL 포맷, 벡터DB 적재 즉시 가능) |
| `final_ontology_tools.py` | 온톨로지 조회 + 정책 RAG 툴 6종 모듈 | `get_langchain_tools()`로 LangGraph `ToolNode` 바인딩 지원 |
| `final_langgraph_agent.py` | LangGraph `StateGraph` 스타터 에이전트 | 4노드 + 조건부 분기 + `--demo` 오프라인 테스트 지원 |
| `final_requirements.txt` | 최소 의존성 목록 | `langgraph`, `langchain-core`, `langchain-google-genai`, `rdflib` |
| `final_dev_README.md` | 개발 연동 가이드 | 현재 문서 |

## 빠른 실행

1. 패키지 설치
   ```bash
   pip install -r final_requirements.txt
   ```
2. API 키 없이 온톨로지 + 정책 청크 연동 테스트
   ```bash
   python3 final_langgraph_agent.py --demo "김해시 시각장애 차상위인데 건보 보조기기 사각지대인지 알려줘"
   ```
3. Gemini LLM + LangGraph 풀 실행
   ```bash
   export GOOGLE_API_KEY="YOUR_API_KEY"
   python3 final_langgraph_agent.py "제주시 거주 지체장애 기초수급자인데 지원받을 수 있는 보조기기랑 개인예산제 알려줘"
   ```

## LangGraph 확장 포인트

- **Tool Calling 에이전트로 전환**: `from final_ontology_tools import get_langchain_tools`로 6개 툴을 `llm.bind_tools(...)` 및 `ToolNode`에 바로 연결할 수 있습니다.
- **벡터 DB 교체**: `final_ontology_tools.py`의 `search_policy_chunks()` 내부만 FAISS/Chroma 리트리버로 교체하면 `final_langgraph_agent.py` 그래프 구조를 건드리지 않고 시맨틱 검색으로 업그레이드됩니다.
