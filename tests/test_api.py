"""End-to-end tests for Stage 2 (back/): FastAPI REST + SSE + SQLite + LangGraph."""

from __future__ import annotations

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from back.database import init_db
from back.main import app


@pytest_asyncio.fixture
async def client():
    await init_db()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac


@pytest.mark.asyncio
async def test_health_and_meta_endpoints(client: AsyncClient):
    res = await client.get("/health")
    assert res.status_code == 200
    body = res.json()
    assert body["status"] == "ok"
    assert body["database"] == "connected"
    assert body["ontology"]["loaded"] is True
    assert body["ontology"]["regions"] == 269
    assert body["ontology"]["pilot_regions_r1"] == 38
    assert body["ontology"]["policy_chunks"] == 1628

    reg = await client.get("/api/v1/meta/regions")
    assert reg.status_code == 200
    reg_body = reg.json()
    assert reg_body["total"] == 269
    assert reg_body["pilot_count"] == 38

    seoul = await client.get("/api/v1/meta/regions", params={"sido": "서울특별시"})
    assert seoul.status_code == 200
    assert seoul.json()["total"] > 0

    pois = await client.get("/api/v1/meta/regions/50110/pois")
    assert pois.status_code == 200
    assert pois.json()["is_pilot_2026"] is True
    assert len(pois.json()["poi_clusters"]) > 0

    dis = await client.get("/api/v1/meta/disabilities")
    assert dis.status_code == 200
    assert set(dis.json()["coverage_gap_codes"]) == {"D03", "D05", "D13", "D14"}

    vch = await client.get("/api/v1/meta/vouchers")
    assert vch.status_code == 200
    assert len(vch.json()["activity_tiers"]) == 15

    mm = await client.get("/api/v1/agent/graph-mermaid")
    assert mm.status_code == 200
    assert "budget_guard" in mm.json()["mermaid"]


@pytest.mark.asyncio
async def test_full_six_step_api_flow_with_sse_and_budget_guard(client: AsyncClient):
    # 1. Create session
    s_res = await client.post("/api/v1/sessions")
    assert s_res.status_code == 201
    sid = s_res.json()["session_id"]

    # 2. Step 01-A: Profile (Jeju Pilot Region + D13 Intellectual -> R1, R7, R8)
    p_res = await client.put(
        f"/api/v1/sessions/{sid}/profile",
        json={
            "writer_role": "본인",
            "birth_date": "1998-05-10",
            "sigungu_code": "50110",
            "welfare_center": "제주장애인종합복지관",
            "primary_disability": "D13",
            "secondary_disabilities": [],
            "severity": "중증",
            "income_bracket": "basic_livelihood",
        },
    )
    assert p_res.status_code == 200
    p_body = p_res.json()
    assert p_body["ontology_context"]["is_pilot_2026_r1"] is True
    assert any(w["code"] == "R7_COVERAGE_GAP" for w in p_body["warnings"])

    # 3. Step 01-B: Budget (activity 15구간 + day 확장형 -> triggers both warnings!)
    b_res = await client.put(
        f"/api/v1/sessions/{sid}/budget",
        json={
            "vouchers": [
                {"id": "activity", "selected": True, "option": "14", "mode": "ref"},
                {"id": "day", "selected": True, "option": "확장형", "mode": "ref"},
            ],
            "conversion_ratio": 20,
            "months": 6,
            "target_pct": 80,
        },
    )
    assert b_res.status_code == 200
    b_body = b_res.json()
    assert b_body["budget"]["monthly_voucher_total"] == 1040000 + 3039520
    assert b_body["budget"]["total_limit"] > 0
    warn_codes = {w["code"] for w in b_body["warnings"]}
    assert "VOUCHER_DAY_DEDUCTION" in warn_codes
    assert "VOUCHER_ACT_15_DIFF" in warn_codes

    # 4. Step 02: Vision chat via SSE
    v_sse = await client.post(
        f"/api/v1/agent/{sid}/vision/chat",
        params={"stream": "true"},
        json={"message": "바리스타 자격증을 따서 카페에서 친구들과 함께 일하고 싶어요."},
    )
    assert v_sse.status_code == 200
    assert "text/event-stream" in v_sse.headers["content-type"]
    assert "event: token" in v_sse.text
    assert "event: state" in v_sse.text
    assert "event: done" in v_sse.text

    # 5. Step 03: Recommend candidates via SSE
    c_sse = await client.post(
        f"/api/v1/agent/{sid}/candidates/recommend",
        params={"stream": "true"},
    )
    assert c_sse.status_code == 200
    assert "event: progress" in c_sse.text
    assert "event: result" in c_sse.text

    # Fetch hydrated session to inspect candidates
    sess_get = await client.get(f"/api/v1/sessions/{sid}")
    assert sess_get.status_code == 200
    candidates = sess_get.json()["candidates"]
    assert len(candidates) >= 6

    # 6. Step 04: Compose 3 plans
    sel_ids = [c["id"] for c in candidates[:4]]
    comp = await client.post(
        f"/api/v1/agent/{sid}/plans/compose",
        json={"selected_candidate_ids": sel_ids},
    )
    assert comp.status_code == 200
    comp_body = comp.json()
    assert len(comp_body["plans"]) == 3
    assert comp_body["budget_valid"] is True

    # 7. Step 05: Modify plan with natural language
    mod = await client.post(
        f"/api/v1/agent/{sid}/plans/modify",
        json={"active_plan_index": 0, "request": "첫 번째 항목 1회 늘려줘"},
    )
    assert mod.status_code == 200
    assert mod.json()["assistant_reply"]

    # 8. Step 06: Finalize rejects overflow with 422 BUDGET_EXCEEDED
    items_len = len(comp_body["plans"][0]["items"])
    overflow_counts = [999] * items_len
    fin_err = await client.post(
        f"/api/v1/agent/{sid}/plans/finalize",
        json={"active_plan_index": 0, "final_counts": overflow_counts},
    )
    assert fin_err.status_code == 422
    assert fin_err.json()["error_code"] == "BUDGET_EXCEEDED"

    # 9. Step 06: Finalize succeeds with valid counts
    valid_counts = [1] * items_len
    fin_ok = await client.post(
        f"/api/v1/agent/{sid}/plans/finalize",
        json={"active_plan_index": 0, "final_counts": valid_counts},
    )
    assert fin_ok.status_code == 200
    share_code = fin_ok.json()["share_code"]
    assert len(share_code) == 8
    assert len(fin_ok.json()["policy_checklist"]) >= 1
    assert len(fin_ok.json()["policy_citations"]) >= 1

    # 10. Shared plan & Export text
    shared = await client.get(f"/api/v1/plans/shared/{share_code}")
    assert shared.status_code == 200
    assert shared.json()["share_code"] == share_code

    exp = await client.get(f"/api/v1/plans/{sid}/export-text")
    assert exp.status_code == 200
    assert "플랜에이블 개인예산 모의 이용계획서" in exp.json()["text"]
