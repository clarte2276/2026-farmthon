"""Unit tests for Stage 1 (agent/): Ontology store, HermiT R1~R8, budget_guard loop, full 6-stage graph."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

import pytest
from langchain_core.messages import AIMessage, HumanMessage

from agent.config import _configure_langsmith_env, build_runnable_config, get_openrouter_api_key, has_valid_openrouter_key, is_langsmith_enabled
from agent.graph import build_planable_graph, get_graph_mermaid
from agent.llm_quota import OpenRouterQuotaExceeded, reserve_openrouter_call
from agent.nodes.candidate_review import candidate_reviewer_node
from agent.nodes.candidate_recommender import ACTIVITY_CATALOG, candidate_recommender_node, ontology_enricher_node
from agent.nodes.plan_composer import plan_composer_node
from agent.nodes.plan_modifier import plan_modifier_node
from agent.ontology_store import get_ontology_store, normalize_disability_code
from agent.plan_rules import count_kind, limit_counts
from agent.state import CandidateReviewOutput, CandidateSelectionOutput, PlanNotesOutput
from agent.tools import calculate_personal_budget, search_assistive_devices


def test_local_agent_guard_does_not_use_supplied_external_credentials(monkeypatch):
    monkeypatch.setenv("PLANABLE_LOCAL_AGENT_ONLY", "true")
    monkeypatch.setenv("OPENROUTER_API_KEY", "test-key-not-sent")
    monkeypatch.setenv("LANGSMITH_API_KEY", "test-tracer-not-sent")
    monkeypatch.setenv("LANGSMITH_TRACING", "true")
    assert not has_valid_openrouter_key()
    assert not is_langsmith_enabled()
    with pytest.raises(RuntimeError):
        get_openrouter_api_key()


def test_langsmith_flag_is_normalized_for_the_sdk(monkeypatch):
    monkeypatch.setenv("PLANABLE_LOCAL_AGENT_ONLY", "false")
    monkeypatch.setenv("LANGSMITH_TRACING", "True")
    monkeypatch.setenv("LANGSMITH_TRACING_V2", "false")
    monkeypatch.setenv("LANGCHAIN_TRACING_V2", "false")
    monkeypatch.setenv("LANGSMITH_API_KEY", "test-tracer-not-sent")
    monkeypatch.setenv("LANGSMITH_PROJECT", "test-project")
    monkeypatch.setenv("LANGCHAIN_PROJECT", "test-project")

    _configure_langsmith_env()

    import os

    assert {os.environ[name] for name in ("LANGSMITH_TRACING", "LANGSMITH_TRACING_V2", "LANGCHAIN_TRACING_V2")} == {"true"}


def test_openrouter_quota_is_shared_and_exhausted_persistently(tmp_path, monkeypatch):
    monkeypatch.setenv("OPENROUTER_DAILY_CALL_LIMIT", "2")
    monkeypatch.setenv("OPENROUTER_QUOTA_PATH", str(tmp_path / "quota.sqlite3"))
    reserve_openrouter_call()
    reserve_openrouter_call()
    with pytest.raises(OpenRouterQuotaExceeded):
        reserve_openrouter_call()
    with pytest.raises(OpenRouterQuotaExceeded):
        reserve_openrouter_call()


def test_session_request_rate_can_be_disabled(monkeypatch):
    from back.config import settings
    from back.services.agent_runner import check_rate_limit

    monkeypatch.setattr(settings, "agent_rate_limit_per_min", 0)
    for _ in range(70):
        check_rate_limit("unlimited-demo-session")


def test_ontology_store_loads_real_data():
    store = get_ontology_store()
    st = store.stats()
    assert st["total_individuals"] == 3181
    assert st["total_edges"] == 3265
    assert st["regions"] == 269
    assert st["pilot_regions_r1"] == 38
    assert st["high_livability_regions_r2"] == 75
    assert st["moderate_gap_regions_r3"] == 25
    assert st["disabilities"] == 17
    assert st["coverage_gap_types_r7"] == 4
    assert st["devices"] == 1015
    assert st["inspection_devices_r4"] == 348
    assert st["low_income_zero_devices_r5"] == 1015
    assert st["high_cost_preapproval_r6"] == 274
    assert st["services"] == 801
    assert st["rules"] == 16
    assert st["poi_clusters"] == 1060
    assert st["personas"] == 3
    assert st["pilot_beneficiaries_r8"] == 2
    assert st["policy_chunks"] == 1628
    assert store.schema_summary()


def test_jeju_physical_low_income_r1_r4_r5_r6_r8_flow():
    """Scenario 1: 제주시 지체장애 기초수급자 -> R1, R4, R5, R6, R8 + full 6-stage flow."""
    graph = build_planable_graph()
    sid = "test-jeju-d01"

    # Step 01: validate_profile
    res1 = graph.invoke(
        {
            "session_id": sid,
            "stage": "validate_profile",
            "profile": {
                "sigungu_code": "50110",
                "sido": "제주특별자치도",
                "sigungu": "제주시",
                "primary_disability": "D01",
                "severity": "중증",
                "income_bracket": "basic_livelihood",
            },
            "budget": {
                "vouchers": [{"id": "activity", "selected": True, "option": "10"}],
                "monthly_voucher_total": 3112000,
                "conversion_ratio": 20,
                "months": 6,
                "monthly_limit": 622400,
                "total_limit": 3734400,
                "target_budget": 1500000,
            },
        },
        config=build_runnable_config(sid, "validate_profile", "50110", "D01"),
    )
    ctx = res1["ontology_context"]
    assert ctx["is_pilot_2026_r1"] is True
    assert ctx["is_pilot_beneficiary_r8"] is True
    assert "PersonalBudgetPilotRegion (R1)" in ctx["inferred_rules"]
    assert "PilotRegionBeneficiary (R8)" in ctx["inferred_rules"]
    assert ctx["poi_summary"]["cluster_count"] > 0

    # Check real R4, R5, R6 device flags for D01
    devs = search_assistive_devices("D01", income_bracket="basic_livelihood", limit=10)
    assert devs["summary_flags"]["inspection_required_count_R4"] > 0
    assert devs["summary_flags"]["low_income_zero_copay_count_R5"] > 0
    assert devs["summary_flags"]["high_cost_nhis_preapproval_count_R6"] > 0

    # Step 02: vision_chat
    res2 = graph.invoke(
        {
            "stage": "vision_chat",
            "user_message": "바리스타 자격증을 따서 카페에서 일하고 싶고 휠체어로 외출할 때 이동 지원도 필요해요.",
        },
        config=build_runnable_config(sid, "vision_chat", "50110", "D01"),
    )
    assert res2["vision_turn_count"] == 1
    assert "바리스타" in res2["vision_summary"]["keywords"]

    # Step 03: recommend_candidates
    res3 = graph.invoke(
        {"stage": "recommend_candidates"},
        config=build_runnable_config(sid, "recommend_candidates", "50110", "D01"),
    )
    cands = res3["candidates"]
    assert len(cands) >= 6
    assert any(c["source_type"] == "assistive_device" for c in cands)
    assert any(c["source_type"] == "welfare_service" for c in cands)

    # Step 04: compose_plans
    selected_ids = [c["id"] for c in cands[:4]]
    res4 = graph.invoke(
        {
            "stage": "compose_plans",
            "selected_candidate_ids": selected_ids,
            "budget_retry_count": 0,
        },
        config=build_runnable_config(sid, "compose_plans", "50110", "D01"),
    )
    assert len(res4["plans"]) == 3
    assert res4["budget_valid"] is True
    for p in res4["plans"]:
        assert p["total_cost"] <= 1500000

    # Step 05: modify_plan
    res5 = graph.invoke(
        {
            "stage": "modify_plan",
            "active_plan_index": 0,
            "modification_request": "첫 번째 항목 두 번 더 늘려줘",
        },
        config=build_runnable_config(sid, "modify_plan", "50110", "D01"),
    )
    assert res5["assistant_reply"]

    # Step 06: finalize_plan
    res6 = graph.invoke(
        {"stage": "finalize_plan", "active_plan_index": 0},
        config=build_runnable_config(sid, "finalize_plan", "50110", "D01"),
    )
    assert len(res6["policy_checklist"]) >= 1
    assert len(res6["policy_citations"]) >= 1


def test_gimhae_visual_near_poverty_r7_coverage_gap():
    """Scenario 2: 김해시 시각장애 차상위 -> R7 건보 사각지대 경고 경로."""
    graph = build_planable_graph()
    sid = "test-gimhae-d03"

    res = graph.invoke(
        {
            "session_id": sid,
            "stage": "validate_profile",
            "profile": {
                "sigungu_code": "48250",
                "sido": "경상남도",
                "sigungu": "김해시",
                "primary_disability": "D03",
                "severity": "중증",
                "income_bracket": "near_poverty",
            },
        },
        config=build_runnable_config(sid, "validate_profile", "48250", "D03"),
    )
    ctx = res["ontology_context"]
    assert ctx["is_pilot_2026_r1"] is False
    assert "CoverageGapDisabilityType (R7)" in ctx["inferred_rules"]
    assert any(w["code"] == "R7_COVERAGE_GAP" for w in res["warnings"])


def test_budget_guard_self_correction_loop():
    """Scenario 3: budget_guard detects overflow on first pass and triggers recompose loop."""
    call_counter = {"n": 0}

    def flaky_composer(state):
        call_counter["n"] += 1
        if call_counter["n"] == 1:
            # Force an overflow plan on pass 1 to verify budget_guard -> plan_composer loop
            bad = {
                "name": "초과 조합",
                "strategy": "balanced",
                "description": "overflow test",
                "tags": ["테스트"],
                "items": [
                    {
                        "candidate_id": "act_cert",
                        "title": "자격증 교육",
                        "source_type": "activity",
                        "unit_price": 100000,
                        "count": 10,
                        "unit_label": "수업",
                        "ontology_badges": [],
                    }
                ],
                "expected_changes": ["테스트"],
            }
            return {"plans": [bad, bad, bad], "active_plan_index": 0}
        good = {
            "name": "조정 완료",
            "strategy": "balanced",
            "description": "fixed",
            "tags": ["테스트"],
            "items": [
                {
                    "candidate_id": "act_cert",
                    "title": "자격증 교육",
                    "source_type": "activity",
                    "unit_price": 100000,
                    "count": 4,
                    "unit_label": "수업",
                    "ontology_badges": [],
                }
            ],
            "expected_changes": ["예산 내 완료"],
        }
        return {"plans": [good, good, good], "active_plan_index": 0}

    with patch("agent.graph.plan_composer_node", side_effect=flaky_composer):
        graph = build_planable_graph()
        res = graph.invoke(
            {
                "session_id": "test-loop",
                "stage": "compose_plans",
                "budget": {"target_budget": 500000},
                "budget_retry_count": 0,
            },
            config=build_runnable_config("test-loop", "compose_plans"),
        )
    assert call_counter["n"] == 2
    assert res["budget_valid"] is True
    assert res["budget_overflow_amount"] == 0


def test_mermaid_graph_export():
    mermaid = get_graph_mermaid()
    assert "supervisor" in mermaid
    assert "profile_validator" in mermaid
    assert "budget_guard" in mermaid
    assert "policy_grounder" in mermaid
    assert "counselor_analyst" in mermaid


def test_disability_normalization_and_d99_devices():
    assert normalize_disability_code("간") == "D09"
    assert normalize_disability_code("간장애") == "D09"
    assert normalize_disability_code("주간활동") != "D09"
    d99 = search_assistive_devices("D99", income_bracket="basic_livelihood", limit=5)
    assert d99["total_matched"] > 0


def test_budget_guard_caps_infinite_loop():
    """Even if composer perpetually overflows, route_budget_check terminates cleanly at retry_count == 2."""
    calls = {"n": 0}

    def always_overflow(_state):
        calls["n"] += 1
        bad = {
            "name": "초과",
            "strategy": "balanced",
            "description": "overflow",
            "tags": [],
            "items": [
                {
                    "candidate_id": "act_cert",
                    "title": "자격증 교육",
                    "source_type": "activity",
                    "unit_price": 500000,
                    "count": 5,
                    "unit_label": "수업",
                    "ontology_badges": [],
                }
            ],
            "expected_changes": [],
        }
        return {"plans": [bad, bad, bad], "active_plan_index": 0}

    with patch("agent.graph.plan_composer_node", side_effect=always_overflow):
        graph = build_planable_graph()
        res = graph.invoke(
            {
                "session_id": "test-cap",
                "stage": "compose_plans",
                "budget": {"target_budget": 100000},
                "budget_retry_count": 0,
            },
            config=build_runnable_config("test-cap", "compose_plans"),
        )
    assert calls["n"] == 2
    assert res["budget_valid"] is False
    assert res["budget_retry_count"] == 2


def test_candidate_recommender_drops_hallucinated_ontology_items():
    """LLM-fabricated assistive_device or welfare_service IDs must be rejected."""
    base_state = {
        "profile": {"primary_disability": "D01", "income_bracket": "basic_livelihood", "sigungu": "제주시"},
        "vision_summary": {"keywords": ["바리스타", "커피"]},
        "messages": [],
    }
    enriched = ontology_enricher_node(base_state)
    state = {**base_state, **enriched}

    fake_out = CandidateSelectionOutput(candidate_ids=[
        "act_cert", "act_cert", "dev_masked_as_activity", "act_phone_booking", "act_waiting_place",
        "dev_HALLUCINATED_9999", "svc_HALLUCINATED_8888",
    ])
    fake_catalog = [*ACTIVITY_CATALOG, {**ACTIVITY_CATALOG[0],
                                    "id": "act_phone_booking", "title": "전화로 차량 예약 준비하기", "unit_price": 0}]
    mock_llm = MagicMock()
    mock_llm.with_structured_output.return_value.invoke.return_value = fake_out

    with (
        patch("agent.nodes.candidate_recommender.has_valid_openrouter_key", return_value=True),
        patch("agent.nodes.candidate_recommender.get_openrouter_llm", return_value=mock_llm),
        patch("agent.nodes.candidate_recommender.ACTIVITY_CATALOG", fake_catalog),
    ):
        res = candidate_recommender_node(state)
    candidates = {c["id"]: c for c in res["candidates"]}
    assert "dev_HALLUCINATED_9999" not in candidates
    assert "svc_HALLUCINATED_8888" not in candidates
    assert "dev_masked_as_activity" not in candidates
    assert candidates["act_cert"]["unit_price"] == 33500
    assert "act_phone_booking" not in candidates and "act_waiting_place" not in candidates
    assert all(c["source_type"] in {"assistive_device", "welfare_service"}
               for c in candidates.values() if c["unit_price"] == 0)
    assert res["response_source"] == "openrouter"
    assert len(candidates) == len(res["candidates"]) >= 6


def test_reviewer_routes_missing_activity_and_transport_to_one_revision():
    message = "배드민턴을 해 보고 싶고 바리스타 자격증 공부와 카페 취업 실습에도 관심 있어요. 운동하러 가기 어려워요."
    out = build_planable_graph(checkpointer=False).invoke({
        "stage": "recommend_candidates", "messages": [HumanMessage(content=message)],
    })
    reviewers = [entry for entry in out["agent_trace"] if entry["agent"] == "candidate_reviewer"]
    assert [entry["details"]["required_ids"] for entry in reviewers] == [["act_badminton", "act_move"], []]
    dispatches = [entry["handoff_to"] for entry in out["agent_trace"] if entry["agent"] == "recommendation_supervisor"]
    assert dispatches == ["candidate_recommender", "END"]
    candidates = {c["id"]: c for c in out["candidates"]}
    assert 6 <= len(candidates) <= 9
    assert candidates["act_move"]["unit_price"] == 13400
    assert candidates["act_badminton"]["unit_price"] == 10000


@pytest.mark.parametrize(("message", "has_match"), [
    ("전동휠체어 보조기기를 찾아보고 싶어요.", True),
    ("복지서비스를 알아보고 싶어요.", False),
])
def test_review_performs_targeted_policy_retrieval_and_marks_unresolved_evidence(message, has_match):
    out = build_planable_graph(checkpointer=False).invoke({
        "stage": "recommend_candidates", "profile": {"primary_disability": "D01"},
        "messages": [HumanMessage(content=message)],
    })
    [lookup] = [entry for entry in out["agent_trace"] if entry["agent"] == "candidate_policy_retriever"]
    assert lookup["details"]["requested_candidate_ids"]
    assert out["recommendation_revisions"] == 1
    assert out["next_agent"] == "END"
    candidates = {c["id"]: c for c in out["candidates"]}
    if has_match:
        matched = lookup["details"]["matched_policy_ids"]
        assert matched
        for cid, chunk_id in matched.items():
            assert candidates[cid]["policy_citation"]["chunk_id"] == chunk_id
            assert "건강보험" in candidates[cid]["policy_citation"]["program_name"]
    else:
        assert not lookup["details"]["matched_policy_ids"]
        assert out["ontology_context"]["candidate_review_notice"]
        for cid in lookup["details"]["requested_candidate_ids"]:
            assert candidates[cid]["policy_citation"] is None
            assert "지원 조건 확인 필요" in candidates[cid]["ontology_badges"]


def test_model_reviewer_accepts_only_known_ids_backed_by_a_user_quote():
    pool = [
        {"id": cid, "title": title, "source_type": "activity", "related_to_vision": True}
        for cid, title in (("act_art", "사진 교실"), ("act_pc", "컴퓨터 수업"))
    ]
    fake = MagicMock()
    fake.with_structured_output.return_value.invoke.return_value = CandidateReviewOutput(missing=[
        {"candidate_id": "act_art", "user_quote": "사진을 찍고"},
        {"candidate_id": "act_pc", "user_quote": "코딩을 배우고"},
    ])
    with (
        patch("agent.nodes.candidate_review.has_valid_openrouter_key", return_value=True),
        patch("agent.nodes.candidate_review.get_openrouter_llm", return_value=fake),
    ):
        out = candidate_reviewer_node({
            "candidate_pool": pool,
            "messages": [HumanMessage(content="사진을 찍고 싶어요."), AIMessage(content="코딩을 배우고 싶으세요?")],
        })
    assert out["recommendation_review"]["model_required_ids"] == ["act_art"]
    assert out["recommendation_review"]["source"] == "openrouter"


def test_composer_leaves_money_and_caps_classes_trials_and_linked_transport():
    selected = ["act_cert", "act_sport", "act_badminton", "act_culture", "act_move"]
    candidates = [{**c, "source_type": "activity"} for c in ACTIVITY_CATALOG]
    state = {"candidates": candidates, "selected_candidate_ids": selected,
             "budget": {"target_budget": 5_000_000, "months": 6}}
    baseline = plan_composer_node(state)["plans"]
    mock_llm = MagicMock()
    mock_llm.with_structured_output.return_value.invoke.return_value = PlanNotesOutput(
        notes=["무조건 77회 참여하세요.", "관심 있는 활동을 차근차근 배워요.", "일흔일곱 번 참여하세요."]
    )
    with (
        patch("agent.nodes.plan_composer.has_valid_openrouter_key", return_value=True),
        patch("agent.nodes.plan_composer.get_openrouter_llm", return_value=mock_llm),
    ):
        result = plan_composer_node(state)
    assert result["response_source"] == "openrouter"
    assert len(result["plans"]) == 3
    for plan, original in zip(result["plans"], baseline):
        assert plan["items"] == original["items"]
        items = plan["items"]
        assert [i["candidate_id"] for i in items] == selected
        assert items[0]["count"] <= 24 and items[1]["count"] <= 48
        assert sum(i["count"] for i in items if count_kind(i) == "experience") <= 2
        assert items[-1]["count"] <= sum(i["count"] for i in items[:-1])
        assert plan["remaining_budget"] > 3_000_000
        assert all("77회" not in desc and "일흔일곱" not in desc for desc in plan["expected_changes"])
    small = plan_composer_node({**state, "budget": {"target_budget": 100_000, "months": 1}})["plans"]
    assert small[2]["total_cost"] <= 60_000
    transport = [{"title": "외출 이동 지원", "unit_label": "외출", "count": 100},
                 {"title": "장애인 콜택시", "unit_label": "회", "count": 100}]
    assert limit_counts(transport, 6) == [0, 0]


def test_modifier_handles_quantities_ordinals_and_zero_budget():
    state = {
        "plans": [{"items": [{"title": "활동 A", "unit_price": 100}, {"title": "활동 B", "unit_price": 200}]}],
        "current_counts": [1, 2],
        "budget": {"target_budget": 0, "total_limit": 1_000},
    }
    result = plan_modifier_node({**state, "modification_request": "두 번째 항목을 10회로 바꿔줘"})
    assert result["current_counts"] == [1, 10]
    assert result["plans"][0]["last_changed_indices"] == [1]
    result = plan_modifier_node({**state, "modification_request": "첫 번째 항목 두 번 더 늘려줘"})
    assert result["current_counts"] == [3, 2]
    assert plan_modifier_node({**state, "modification_request": "두 번 더 늘려줘"})["current_counts"] == [1, 2]
    result = plan_modifier_node({
        **state, "current_counts": [10**9, 10**9], "modification_request": "예산에 맞춰줘",
    })
    assert result["current_counts"] == [0, 0]
    assert calculate_personal_budget(100, conversion_ratio=11, target_budget=0)["target_budget"] == 0


def test_runnable_config_langsmith_metadata():
    cfg = build_runnable_config("sess-123", "compose_plans", "50110", "D01")
    assert cfg["configurable"]["thread_id"] == "sess-123"
    assert cfg["run_name"] == "planable_compose_plans"
    assert "planable" in cfg["tags"] and "multi-agent" in cfg["tags"] and "compose_plans" in cfg["tags"] and "D01" in cfg["tags"]
    assert cfg["metadata"]["session_id"] == "sess-123"
    assert cfg["metadata"]["thread_id"] == "sess-123"
    assert cfg["metadata"]["sigungu_code"] == "50110"
    assert cfg["metadata"]["architecture"] == "neuro-symbolic-multi-agent"
    assert cfg["metadata"]["langsmith_project"]
    assert cfg["metadata"]["langsmith_enabled"] == is_langsmith_enabled()


def test_multi_agent_handoff_trace_and_counselor_analyst():
    """Verify supervisor handoffs, ontology application trace, and counselor brief synthesis."""
    graph = build_planable_graph()
    sid = "test-multi-agent-counselor"

    res1 = graph.invoke(
        {
            "session_id": sid,
            "stage": "validate_profile",
            "profile": {
                "writer_role": "본인",
                "birth_date": "1998-05-10",
                "age": 28,
                "sigungu_code": "50110",
                "sido": "제주특별자치도",
                "sigungu": "제주시",
                "welfare_center": "제주장애인종합복지관",
                "primary_disability": "D13",
                "severity": "중증",
                "income_bracket": "basic_livelihood",
            },
            "budget": {
                "vouchers": [{"id": "activity", "selected": True, "option": "10", "resolved_monthly_krw": 3112000}],
                "monthly_voucher_total": 3112000,
                "conversion_ratio": 20,
                "months": 6,
                "monthly_limit": 622400,
                "total_limit": 3734400,
                "target_budget": 1500000,
            },
        },
        config=build_runnable_config(sid, "validate_profile", "50110", "D13"),
    )
    assert [t["agent"] for t in res1["agent_trace"][-2:]] == ["supervisor", "profile_validator"]
    assert res1["agent_trace"][-2]["handoff_to"] == "profile_validator"

    res2 = graph.invoke(
        {"stage": "vision_chat", "user_message": "바리스타 자격증을 따고 친구 모임에도 나가고 싶어요."},
        config=build_runnable_config(sid, "vision_chat", "50110", "D13"),
    )
    assert [t["agent"] for t in res2["agent_trace"][-2:]] == ["supervisor", "vision_interviewer"]

    res3 = graph.invoke(
        {"stage": "recommend_candidates"},
        config=build_runnable_config(sid, "recommend_candidates", "50110", "D13"),
    )
    assert [t["agent"] for t in res3["agent_trace"][-5:]] == [
        "supervisor",
        "ontology_enricher",
        "candidate_recommender",
        "candidate_reviewer",
        "recommendation_supervisor",
    ]
    assert res3["recommendation_revisions"] == 0

    selected_ids = [c["id"] for c in res3["candidates"][:4]]
    res4 = graph.invoke(
        {"stage": "compose_plans", "selected_candidate_ids": selected_ids, "budget_retry_count": 0},
        config=build_runnable_config(sid, "compose_plans", "50110", "D13"),
    )
    assert [t["agent"] for t in res4["agent_trace"][-3:]] == ["supervisor", "plan_composer", "budget_guard"]

    res6 = graph.invoke(
        {"stage": "finalize_plan", "active_plan_index": 0},
        config=build_runnable_config(sid, "finalize_plan", "50110", "D13"),
    )
    assert [t["agent"] for t in res6["agent_trace"][-2:]] == ["supervisor", "policy_grounder"]

    res7 = graph.invoke(
        {
            "stage": "counselor_report",
            "active_plan_index": 0,
            "chat_history": [
                {"step": "vision", "role": "user", "content": "바리스타 자격증을 따고 친구 모임에도 나가고 싶어요."},
                {"step": "simulation", "role": "user", "content": "첫 번째 항목 1회 늘려줘"},
            ],
        },
        config=build_runnable_config(sid, "counselor_report", "50110", "D13"),
    )
    assert [t["agent"] for t in res7["agent_trace"][-2:]] == ["supervisor", "counselor_analyst"]
    report = res7["counselor_report"]
    assert report["applicant"]["birth_date"] == "1998-05-10"
    assert report["applicant"]["is_pilot_2026"] is True
    assert "바리스타" in report["chat_analysis"]["core_interests"]
    assert len(report["chat_analysis"]["transcript"]) == 2
    assert len(report["user_plan"]["items"]) >= 1
    assert len(report["user_plan"]["policy_checklist"]) >= 1
    assert report["verified_sources"]["region_basis"]["is_pilot_2026"] is True
    assert any(d["is_nhis_coverage_gap"] for d in report["verified_sources"]["disability_basis"])
    assert len(report["verified_sources"]["policy_documents"]) >= 1
    assert all(doc["document_title"] and doc["program_name"] for doc in report["verified_sources"]["policy_documents"])
