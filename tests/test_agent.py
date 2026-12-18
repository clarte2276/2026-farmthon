"""Unit tests for Stage 1 (agent/): Ontology store, HermiT R1~R8, budget_guard loop, full 6-stage graph."""

from __future__ import annotations

from unittest.mock import patch

from agent.config import build_runnable_config
from agent.graph import build_planable_graph, get_graph_mermaid
from agent.ontology_store import get_ontology_store
from agent.tools import search_assistive_devices


def test_ontology_store_loads_real_data():
    store = get_ontology_store()
    st = store.stats()
    assert st["regions"] == 269
    assert st["pilot_regions_r1"] == 38
    assert st["disabilities"] == 17
    assert st["coverage_gap_types_r7"] == 4
    assert st["devices"] == 1015
    assert st["inspection_devices_r4"] == 348
    assert st["low_income_zero_devices_r5"] == 1015
    assert st["high_cost_preapproval_r6"] == 274
    assert st["services"] == 801
    assert st["rules"] == 16
    assert st["poi_clusters"] == 1060
    assert st["policy_chunks"] == 1628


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
    assert "profile_validator" in mermaid
    assert "budget_guard" in mermaid
    assert "policy_grounder" in mermaid
