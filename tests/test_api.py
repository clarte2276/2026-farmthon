"""End-to-end tests for Stage 2 (back/): FastAPI REST + SSE + SQLite + LangGraph."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from back.config import settings
from back.database import AsyncSessionLocal, purge_expired_data
from back.main import app
from back.models.session import ChatMessage, PlanSession, SharedPlan
from back.services.voucher_calc import get_eligible_vouchers


@pytest_asyncio.fixture
async def client():
    transport = ASGITransport(app=app)
    async with app.router.lifespan_context(app), AsyncClient(transport=transport, base_url="http://test") as ac:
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
    assert '"response_source": "local_rules"' in v_sse.text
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
    for ids in (["missing"], [sel_ids[0], sel_ids[0]]):
        invalid = await client.post(f"/api/v1/agent/{sid}/plans/compose", json={"selected_candidate_ids": ids})
        assert invalid.status_code == 422
        assert invalid.json()["error_code"] == "INVALID_CANDIDATES"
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
    assert len(share_code) == 16
    assert len(fin_ok.json()["policy_checklist"]) >= 1
    assert len(fin_ok.json()["policy_citations"]) >= 1

    # The local monitor records real chain callbacks across the entire app flow.
    feed = (await client.get("/api/v1/demo/trace")).json()
    events = feed["events"]
    assert feed["scope"] and feed["cursor"] == len(events)
    assert {e["stage"] for e in events if e["kind"] == "run_end"} >= {
        "validate_profile", "vision_chat", "recommend_candidates", "compose_plans",
        "modify_plan", "finalize_plan",
    }
    completed = {e["node"]: e for e in events if e["kind"] == "node_end"}
    assert set(completed) >= {"supervisor", "profile_validator", "vision_interviewer", "ontology_enricher",
        "candidate_recommender", "candidate_reviewer", "recommendation_supervisor", "plan_composer",
        "plan_modifier", "budget_guard", "policy_grounder"}
    assert completed["ontology_enricher"]["details"]["devices_found"] > 0
    assert completed["ontology_enricher"]["details"]["assistive_devices"]
    assert completed["ontology_enricher"]["details"]["welfare_services"]
    assert completed["ontology_enricher"]["handoff_to"] == "candidate_recommender"
    pv_onto = completed["profile_validator"]["ontology"]
    assert [s["id"] for s in pv_onto["steps"]] == ["region", "poi", "disability"]
    assert {"R1", "R7", "R8"} <= {r["code"] for r in pv_onto["triggered_rules"]}
    assert pv_onto["steps"][0]["items"] and pv_onto["steps"][1]["items"] and pv_onto["steps"][2]["items"]
    oe_onto = completed["ontology_enricher"]["ontology"]
    assert [s["id"] for s in oe_onto["steps"]] == ["device", "service", "rule", "rag"]
    assert oe_onto["steps"][0]["items"] and oe_onto["steps"][1]["items"] and oe_onto["steps"][3]["items"]
    assert completed["candidate_recommender"]["ontology"]["steps"][0]["id"] == "grounding"
    assert [s["id"] for s in completed["policy_grounder"]["ontology"]["steps"]] == ["rule", "rag"]
    assert completed["candidate_recommender"]["details"]["candidate_titles"]
    assert completed["budget_guard"]["details"]["target_budget"] > 0
    assert all("messages" not in e and "inputs" not in e and "outputs" not in e for e in events)
    trace_blob = json.dumps(events, ensure_ascii=False)
    assert "1998-05-10" not in trace_blob and "제주장애인종합복지관" not in trace_blob and "source_file" not in trace_blob
    assert all(e["duration_ms"] >= 0 for e in events if "duration_ms" in e)
    assert len({e["run_id"] for e in events if e["kind"] == "run_start"}) >= 6
    empty = (await client.get("/api/v1/demo/trace", params={"after": feed["cursor"], "scope": feed["scope"]})).json()
    assert empty["events"] == []
    graph = (await client.get("/api/v1/demo/graph")).json()
    assert {"source": "ontology_enricher", "target": "candidate_recommender", "conditional": False} in graph["edges"]
    assert graph["ontology_stats"]["total_individuals"] == 3181
    assert graph["ontology_stats"]["policy_chunks"] == 1628
    assert graph["ontology_stats"]["nhis_devices"] == 473
    assert graph["ontology_stats"]["kead_devices"] == 452
    assert graph["ontology_stats"]["mohw_devices"] == 90
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as other:
        other_feed = (await other.get("/api/v1/demo/trace", params={"scope": feed["scope"]})).json()
        assert other_feed["events"] == [] and not other_feed["scope"]
        await other.post("/api/v1/sessions")
        other_feed = (await other.get("/api/v1/demo/trace", params={"scope": feed["scope"]})).json()
        assert other_feed["events"] == [] and other_feed["scope"] != feed["scope"]

    # 10. Shared plan & Export text
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as reader:
        shared = await reader.get(f"/api/v1/plans/shared/{share_code}")
    assert shared.status_code == 200
    assert shared.headers["Cache-Control"] == "no-store"
    assert shared.json()["share_code"] == share_code
    snapshot = shared.json()["snapshot"]
    assert sid not in shared.text
    assert set(snapshot) == {"budget", "plan"}
    assert "policy_checklist" not in shared.json()
    assert "1998-05-10" not in shared.text
    assert snapshot["plan"]["items"][0]["count"] == 1

    exp = await client.get(f"/api/v1/plans/{sid}/export-text")
    assert exp.status_code == 200
    assert "온토리 개인예산 모의 이용계획서" in exp.json()["text"]
    assert "지적장애" in exp.json()["text"]
    assert "바우처:" in exp.json()["text"]

    # 11. Counselor report endpoint: requires session cookie & returns all 4 required sections
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as other:
        assert (await other.get(f"/api/v1/plans/{sid}/counselor-report")).status_code == 404
    counselor_res = await client.get(f"/api/v1/plans/{sid}/counselor-report")
    assert counselor_res.status_code == 200
    report = counselor_res.json()
    assert report["share_code"] == share_code
    assert report["applicant"]["birth_date"] == "1998-05-10"
    assert report["applicant"]["welfare_center"] == "제주장애인종합복지관"
    assert report["applicant"]["income_bracket_label"] == "기초생활수급자"
    assert len(report["applicant"]["vouchers"]) == 2
    assert "바리스타" in report["chat_analysis"]["core_interests"]
    assert any(m["step"] == "vision" and m["role"] == "user" for m in report["chat_analysis"]["transcript"])
    assert any(m["step"] == "simulation" and m["role"] == "user" for m in report["chat_analysis"]["transcript"])
    assert len(report["chat_analysis"]["counseling_points"]) >= 1
    assert len(report["user_plan"]["items"]) >= 1
    assert len(report["user_plan"]["policy_checklist"]) >= 1
    assert report["verified_sources"]["region_basis"]["is_pilot_2026"] is True
    assert len(report["verified_sources"]["policy_documents"]) >= 1
    assert all(doc["document_title"] and doc["excerpt"] for doc in report["verified_sources"]["policy_documents"])

    # 12. Counselor share endpoint creates a separate web-viewable share link
    c_share = await client.post(f"/api/v1/plans/{sid}/counselor-share")
    assert c_share.status_code == 200
    c_code = c_share.json()["share_code"]
    assert len(c_code) == 16 and c_code != share_code
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as counselor_reader:
        c_shared = await counselor_reader.get(f"/api/v1/plans/shared/{c_code}")
    assert c_shared.status_code == 200
    c_body = c_shared.json()
    assert c_body["report_type"] == "counselor"
    assert sid not in c_shared.text
    assert c_body["counselor_report"]["applicant"]["welfare_center"] == "제주장애인종합복지관"
    assert c_body["snapshot"]["plan"]["name"]
    assert len(c_body["counselor_report"]["verified_sources"]["policy_documents"]) >= 1

    # A changed budget invalidates the draft combinations, not the previously shared plan.
    changed = await client.put(f"/api/v1/sessions/{sid}/budget", json={
        "vouchers": [{"id": "activity", "option": "14"}],
        "target_budget": 0,
    })
    state = changed.json()
    assert state["budget"]["total_limit"] > 0
    assert state["budget"]["target_budget"] == 0
    assert state["status"] == "draft" and state["current_step"] == 2
    assert state["plans"] == [] and state["share_code"] is None
    assert (await client.get(f"/api/v1/plans/{sid}/export-text")).status_code == 400

    recomposed = await client.post(f"/api/v1/agent/{sid}/plans/compose", json={"selected_candidate_ids": sel_ids})
    assert recomposed.status_code == 200
    zero_plan = recomposed.json()["plans"][0]
    assert zero_plan["total_cost"] == zero_plan["remaining_budget"] == 0
    one_paid_item = [int(item["unit_price"] > 0) for item in zero_plan["items"]]
    assert any(one_paid_item)
    overflow = await client.post(f"/api/v1/agent/{sid}/plans/finalize", json={"final_counts": one_paid_item})
    assert overflow.status_code == 422
    assert overflow.json()["detail"]["target_budget"] == 0
    reconfirmed = await client.post(f"/api/v1/agent/{sid}/plans/finalize", json={})
    assert reconfirmed.status_code == 200
    assert reconfirmed.json()["share_code"] != share_code
    original_share = await client.get(f"/api/v1/plans/shared/{share_code}")
    assert original_share.json()["snapshot"] == snapshot

    # A disability change also invalidates recommendations and refreshes voucher warnings.
    personalized = await client.put(f"/api/v1/sessions/{sid}/profile", json={
        "birth_date": "1998-05-10", "sigungu_code": "50110", "primary_disability": "D01",
    })
    state = personalized.json()
    assert state["status"] == "draft" and state["current_step"] == 1
    assert state["candidates"] == [] and state["policy_checklist"] == []
    assert state["budget"]["target_budget"] == 0
    assert state["budget"]["eligibility"]["day"]["eligible"] is False
    assert "R7_COVERAGE_GAP" not in {w["code"] for w in state["warnings"]}


@pytest.mark.asyncio
async def test_recommendation_stream_reports_actual_revision_and_saves_reviewed_candidates(client: AsyncClient):
    sid = (await client.post("/api/v1/sessions")).json()["session_id"]
    flow = f"/api/v1/agent/{sid}"
    message = "배드민턴을 해 보고 싶고 바리스타 자격증 공부와 카페 취업 실습에도 관심 있어요. 운동하러 가기 어려워요."
    sent = await client.post(f"{flow}/vision/chat", json={"message": message})
    assert sent.status_code == 200
    result = await client.post(f"{flow}/candidates/recommend?stream=true")
    assert result.status_code == 200
    assert "빠진 활동이나 도움 확인하기" in result.text
    assert "빠진 활동과 도움 보완하기" in result.text
    assert result.text.index("빠진 활동과 도움 보완하기") < result.text.index("event: result")
    saved = (await client.get(f"/api/v1/sessions/{sid}")).json()
    assert {"act_move", "act_badminton"} <= {candidate["id"] for candidate in saved["candidates"]}
    plain = await client.post(f"{flow}/candidates/recommend?stream=false")
    assert plain.status_code == 200
    assert plain.json()["candidates"] == saved["candidates"]


@pytest.mark.asyncio
async def test_ineligible_vouchers_excluded_and_multiturn_no_message_duplication(client: AsyncClient):
    s_res = await client.post("/api/v1/sessions")
    sid = s_res.json()["session_id"]

    # 28-year-old with D01 (지체장애): eligible for activity ONLY (not day/after/rehab)
    p_res = await client.put(
        f"/api/v1/sessions/{sid}/profile",
        json={
            "writer_role": "본인",
            "birth_date": "1998-05-10",
            "sigungu_code": "50110",
            "primary_disability": "D01",
            "severity": "중증",
            "income_bracket": "general",
        },
    )
    assert p_res.status_code == 200

    # Submit activity (eligible) + day & after (both ineligible)
    b_res = await client.put(
        f"/api/v1/sessions/{sid}/budget",
        json={
            "vouchers": [
                {"id": "activity", "selected": True, "option": "10", "mode": "ref"},
                {"id": "day", "selected": True, "option": "확장형", "mode": "ref"},
                {"id": "after", "selected": True, "option": "방과후", "mode": "ref"},
            ],
            "conversion_ratio": 20,
            "months": 6,
            "target_pct": 75,
        },
    )
    assert b_res.status_code == 200
    b_body = b_res.json()
    # Only activity (11구간 = 3,112,000) should count; ineligible day/after excluded
    assert b_body["budget"]["monthly_voucher_total"] == 3112000
    assert b_body["budget"]["target_pct"] == 75
    warn_codes = {w["code"] for w in b_body["warnings"]}
    assert "INELIGIBLE_DAY" in warn_codes
    assert "INELIGIBLE_AFTER" in warn_codes
    assert "VOUCHER_DAY_DEDUCTION" not in warn_codes

    blank = await client.post(f"/api/v1/agent/{sid}/vision/chat", json={"message": "  "})
    assert blank.status_code == 422

    # Multi-turn vision chat must restore from SQLite without duplicate messages.
    for msg in ("바리스타를 배우고 싶어요", "카페에서 일하는 하루를 꿈꿔요"):
        r = await client.post(
            f"/api/v1/agent/{sid}/vision/chat",
            params={"stream": "false"},
            json={"message": msg},
        )
        assert r.status_code == 200

    restored = (await client.get("/api/v1/sessions/current")).json()
    assert restored["session_id"] == sid
    assert [msg["role"] for msg in restored["chat_messages"]] == ["assistant", "user", "assistant", "user", "assistant"]


@pytest.mark.asyncio
async def test_chat_history_rolls_without_blocking_new_turns(client: AsyncClient):
    sid = (await client.post("/api/v1/sessions")).json()["session_id"]
    async with AsyncSessionLocal.begin() as db:
        db.add_all([
            ChatMessage(session_id=sid, step="vision", role=role, content=f"old-{turn}-{role}")
            for turn in range(100) for role in ("user", "assistant")
        ])
    res = await client.post(f"/api/v1/agent/{sid}/vision/chat", json={"message": "새 예시 대화를 이어 가요."})
    assert res.status_code == 200
    saved = (await client.get(f"/api/v1/sessions/{sid}")).json()["chat_messages"]
    assert len(saved) == 201
    assert saved[1]["content"] == "old-1-user"
    assert saved[-2]["content"] == "새 예시 대화를 이어 가요."


@pytest.mark.asyncio
async def test_private_endpoints_require_signed_cookie(client: AsyncClient):
    created = await client.post("/api/v1/sessions")
    sid = created.json()["session_id"]
    assert "HttpOnly" in created.headers["set-cookie"]
    assert "samesite=strict" in created.headers["set-cookie"].lower()
    assert created.headers["cache-control"] == "no-store"
    assert (await client.get("/api/v1/sessions/current")).json()["session_id"] == sid
    cookie = client.cookies.get("planable_session")
    assert cookie
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as other:
        assert (await other.get(f"/api/v1/sessions/{sid}")).status_code == 404
        assert (await other.put(f"/api/v1/sessions/{sid}/profile", json={})).status_code == 404
        assert (await other.post(f"/api/v1/agent/{sid}/candidates/recommend")).status_code == 404
        assert (await other.get(f"/api/v1/plans/{sid}/export-text")).status_code == 404
        assert (await other.get("/api/v1/sessions/current", headers={"Cookie": f"planable_session={sid}"})).status_code == 404
        await other.post("/api/v1/sessions")
        assert (await other.get(f"/api/v1/sessions/{sid}")).status_code == 404
        replacement = "0" if cookie[-1] != "0" else "1"
        tampered = cookie[:-1] + replacement
        assert (await other.get("/api/v1/sessions/current", headers={"Cookie": f"planable_session={tampered}"})).status_code == 404


@pytest.mark.asyncio
async def test_expired_private_data_and_shares_are_purged(client: AsyncClient):
    sid = (await client.post("/api/v1/sessions")).json()["session_id"]
    code = f"P{sid.replace('-', '')[:7].upper()}"
    async with AsyncSessionLocal.begin() as db:
        session = await db.get(PlanSession, sid)
        session.created_at = datetime.now(timezone.utc) - timedelta(days=31)
        db.add(SharedPlan(share_code=code, session_id=sid))
    assert (await client.get("/api/v1/sessions/current")).status_code == 404
    await purge_expired_data()
    async with AsyncSessionLocal() as db:
        assert await db.get(PlanSession, sid) is None
        assert await db.get(SharedPlan, code) is None


@pytest.mark.asyncio
async def test_production_cookie_origin_and_validation_privacy(client: AsyncClient, monkeypatch):
    monkeypatch.setattr(settings, "app_env", "production")
    cross = await client.post("/api/v1/sessions", headers={"Origin": "https://elsewhere.invalid"})
    assert cross.status_code == 403 and "set-cookie" not in cross.headers
    assert cross.headers["cache-control"] == "no-store"
    async with AsyncClient(transport=ASGITransport(app=app), base_url="https://test") as browser:
        created = await browser.post("/api/v1/sessions", headers={"Origin": "https://test"})
        cookie = created.headers["set-cookie"]
        assert cookie.startswith("__Host-planable_session=") and "Secure" in cookie
        sid = created.json()["session_id"]
        unexpected = "private-data-" * 30
        malformed = await browser.put(f"/api/v1/sessions/{sid}/profile", json={"welfare_center": unexpected})
        assert malformed.status_code == 422
        assert unexpected not in malformed.text


@pytest.mark.asyncio
async def test_budget_rejects_duplicate_vouchers_and_respects_zero_limit(client: AsyncClient):
    sid = (await client.post("/api/v1/sessions")).json()["session_id"]
    url = f"/api/v1/sessions/{sid}"
    activity = {"id": "activity", "option": "10"}
    res = await client.put(f"{url}/budget", json={
        "vouchers": [activity], "target_budget": 1_000_000,
    })
    assert res.status_code == 200
    assert res.json()["budget"]["target_budget"] == res.json()["budget"]["total_limit"] == 0

    profile = {"birth_date": "1998-05-10", "sigungu_code": "50110", "primary_disability": "D01"}
    assert (await client.put(f"{url}/profile", json={**profile, "birth_date": "1998-02-30"})).status_code == 422
    assert (await client.put(f"{url}/profile", json=profile)).status_code == 200
    duplicate = await client.put(f"{url}/budget", json={"vouchers": [activity, activity]})
    assert duplicate.status_code == 422
    assert duplicate.json()["error_code"] == "DUPLICATE_VOUCHER"

    voucher = {"id": "activity", "mode": "manual", "manual_amount": 104}
    body = {"vouchers": [voucher], "months": 1, "target_pct": 100}
    for months in range(1, 7):
        res = await client.put(f"{url}/budget", json={**body, "months": months})
        assert res.status_code == 200
        budget = res.json()["budget"]
        assert budget["conversion_ratio"] == 20
        assert budget["target_budget"] == 20 * months
    assert (await client.put(f"{url}/budget", json={**body, "conversion_ratio": 11})).status_code == 422
    assert (await client.put(f"{url}/budget", json={**body, "months": 7})).status_code == 422


@pytest.mark.asyncio
async def test_add_unpriced_activity_stays_separate_through_finalize_share_and_export(client: AsyncClient):
    sid = (await client.post("/api/v1/sessions")).json()["session_id"]
    draft = f"/api/v1/sessions/{sid}"
    flow = f"/api/v1/agent/{sid}"
    assert (await client.put(f"{draft}/profile", json={"sigungu_code": "11305", "birth_date": "1998-05-10", "primary_disability": "D13"})).status_code == 200
    assert (await client.put(f"{draft}/budget", json={"vouchers": [{"id": "activity", "option": "10"}], "months": 2})).status_code == 200
    await client.post(f"{flow}/vision/chat", json={"message": "바리스타 자격증을 준비하고 싶어요."})
    await client.post(f"{flow}/candidates/recommend")
    comp = await client.post(f"{flow}/plans/compose", json={"selected_candidate_ids": ["act_cert"]})
    assert comp.status_code == 200
    before = comp.json()["plans"][0]
    modified = await client.post(f"{flow}/plans/modify", json={"request": "정보처리기사 자격증 추가해 줘"})
    assert modified.status_code == 200
    changed = modified.json()["plan"]
    first, new = changed["items"]
    assert first == before["items"][0]
    assert new["title"] == "정보처리기사 자격증" and new["unit_price"] is None and new["count"] == 1
    assert changed["total_cost"] == before["total_cost"]
    assert "비용 확인" in modified.json()["assistant_reply"]
    excess = await client.post(f"{flow}/plans/finalize", json={"final_counts": [first["count"], 77]})
    assert excess.status_code == 422 and excess.json()["error_code"] == "COUNT_LIMIT"
    ok = await client.post(f"{flow}/plans/finalize", json={"final_counts": [first["count"], 1]})
    assert ok.status_code == 200
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as reader:
        shared = (await reader.get(f"/api/v1/plans/shared/{ok.json()['share_code']}")).json()["snapshot"]
        assert set(shared) == {"budget", "plan"}
        assert shared["plan"]["items"][-1]["unit_price"] is None
        assert shared["plan"]["total_cost"] == before["total_cost"]
    exported = (await client.get(f"/api/v1/plans/{sid}/export-text")).json()["text"]
    assert "정보처리기사 자격증 1수업: 비용 확인 필요" in exported
    assert "합계" in exported or "계산에 넣지 않았어요" in exported
    assert "[참고 정책·지침 원문 출처]" in exported and "쪽" in exported
    assert not any(term in exported for term in (".md", "<br>", "**", " | ", "전환 비율", "온톨로지", "OpenRouter"))


@pytest.mark.parametrize(("age", "eligible"), [
    (5, {"rehab"}),
    (6, {"activity", "after", "rehab"}),
    (17, {"activity", "after", "rehab"}),
    (18, {"activity", "day"}),
    (64, {"activity", "day"}),
    (65, set()),
])
def test_voucher_eligibility_boundaries(age, eligible):
    assert {key for key, value in get_eligible_vouchers(age, ["D13"]).items() if value["eligible"]} == eligible


@pytest.mark.asyncio
async def test_legacy_shared_plan_hides_private_session_fields(client: AsyncClient):
    sid = (await client.post("/api/v1/sessions")).json()["session_id"]
    async with AsyncSessionLocal() as db:
        db.add(SharedPlan(
            share_code="LEGACY00",
            session_id=sid,
            plan_snapshot_json=json.dumps({
                "session_id": sid,
                "profile": {"birth_date": "1998-05-10", "sido": "제주특별자치도"},
                "plan": {"name": "이전 계획", "items": []},
            }),
        ))
        await db.commit()
    res = await client.get("/api/v1/plans/shared/legacy00")
    assert res.status_code == 200
    assert res.json()["snapshot"]["plan"]["name"] == "이전 계획"
    assert set(res.json()["snapshot"]) == {"budget", "plan"}
    assert sid not in res.text


def test_local_programs_grounding_and_lean_fields():
    from back.services.local_programs import match_local_programs

    seoul_progs = match_local_programs(
        "서울특별시",
        "강북구",
        {"candidate_id": "act_culture", "title": "무장애 문화·나들이 체험", "source_type": "activity"},
        age=30,
    )
    assert len(seoul_progs) >= 1
    assert set(seoul_progs[0]) == {"title", "org", "place", "schedule", "fee", "status", "apply_url"}
    assert seoul_progs[0]["apply_url"].startswith("https://yeyak.seoul.go.kr/")
    assert "강북구" in seoul_progs[0]["place"]
    assert all("어린이" not in p["title"] and "유아" not in p["org"] for p in seoul_progs)

    # Transit programs must exclude billing surcharges ("추가결재"/"추가요금")
    move_progs = match_local_programs(
        "서울특별시",
        "강북구",
        {"candidate_id": "act_move", "title": "외출·활동 이동 지원", "source_type": "activity"},
        age=30,
    )
    assert len(move_progs) >= 2
    assert all("추가결재" not in p["title"] and "추가요금" not in p["org"] for p in move_progs)
    assert all("장애인버스" in p["title"] for p in move_progs)

    # Must not force unrelated astronomy/plant classes onto certificate/coffee activities
    assert match_local_programs(
        "서울특별시",
        "강북구",
        {"candidate_id": "act_cert", "title": "자격증 준비 수업", "source_type": "activity"},
        age=30,
    ) == []
    assert match_local_programs(
        "서울특별시",
        "강북구",
        {"candidate_id": "act_coffee", "title": "커피 소모임", "source_type": "activity"},
        age=30,
    ) == []

    # Must never fabricate programs for regions without real program data
    jeju_progs = match_local_programs(
        "제주특별자치도",
        "제주시",
        {"candidate_id": "act_culture", "title": "무장애 문화·나들이 체험", "source_type": "activity"},
    )
    assert jeju_progs == []

    # Non-activity items must not receive local activity programs
    dev_progs = match_local_programs(
        "서울특별시",
        "강북구",
        {"candidate_id": "dev_1", "title": "전동휠체어 나군", "source_type": "assistive_device"},
    )
    assert dev_progs == []


@pytest.mark.asyncio
async def test_expired_shared_plan_returns_410(client: AsyncClient):
    s_res = await client.post("/api/v1/sessions")
    sid = s_res.json()["session_id"]
    exp_code = f"E{sid.replace('-', '')[:7].upper()}"

    async with AsyncSessionLocal() as db:
        db.add(
            SharedPlan(
                share_code=exp_code,
                session_id=sid,
                plan_snapshot_json="{}",
                policy_checklist_json="[]",
                expires_at=datetime.now(timezone.utc) - timedelta(days=1),
            )
        )
        await db.commit()

    res = await client.get(f"/api/v1/plans/shared/{exp_code}")
    assert res.status_code == 410
    assert res.json()["error_code"] == "SHARE_EXPIRED"
