from __future__ import annotations

import re
import struct
from pathlib import Path
from unittest.mock import MagicMock, patch

from langchain_core.messages import AIMessage, HumanMessage

from agent.nodes.vision_interviewer import vision_interviewer_node
from agent.ontology_store import get_ontology_store
from agent.presentation import citation_for_display, checklist_for_display, plain_badges, policy_detail
from agent.state import VisionTurnOutput

ROOT = Path(__file__).resolve().parents[1]
FRONT = ROOT / "front"


def test_vision_asks_about_experience_and_certificate_without_api_key():
    first = vision_interviewer_node({"user_message": "배드민턴하고 싶어"})
    assert "쳐 본 적" in first["assistant_reply"] and "하루" not in first["assistant_reply"]
    next_turn = vision_interviewer_node({"user_message": "처음이에요", "messages": first["messages"]})
    assert "혼자" in next_turn["assistant_reply"] and "같이" in next_turn["assistant_reply"]
    cert = vision_interviewer_node({"user_message": "자격증에 관심이 있어요."})
    assert "어떤 자격증" in cert["assistant_reply"] and "바리스타" not in cert["assistant_reply"]


def test_open_followup_uses_latest_user_topic_not_assistant_guesses():
    result = vision_interviewer_node({
        "messages": [HumanMessage(content="친구와 배드민턴을 치고 싶어요."), AIMessage(content="바리스타나 카페는 어때요?")],
        "user_message": "흠 그리고 또 뭘 하면 좋을까",
    })
    assert "배드민턴" in result["assistant_reply"]
    assert not any(word in result["assistant_reply"] + repr(result["vision_summary"]) for word in ("바리스타", "카페"))


def test_vision_discards_model_answer_that_invents_cafe_context():
    fake = MagicMock()
    fake.with_structured_output.return_value.invoke.return_value = VisionTurnOutput(
        reply="카페에서 커피를 만들어 보는 건 어때요?", keywords=["커피"], goals=["바리스타"],
    )
    with (patch("agent.nodes.vision_interviewer.has_valid_openrouter_key", return_value=True),
          patch("agent.nodes.vision_interviewer.get_openrouter_llm", return_value=fake)):
        result = vision_interviewer_node({"user_message": "친구를 만나고 싶어"})
    fake.with_structured_output.assert_called_once_with(VisionTurnOutput)
    assert result["response_source"] == "local_rules"
    assert "친구" in result["assistant_reply"] and "카페" not in result["assistant_reply"]
    assert "커피" not in result["vision_summary"]["keywords"]


def test_vision_uses_grounded_model_reply_when_available():
    fake = MagicMock()
    reply = "공원 사진을 찍어 보고 싶으시군요. 어떤 풍경부터 담아 보고 싶으세요?"
    fake.with_structured_output.return_value.invoke.return_value = VisionTurnOutput(reply=reply, keywords=["사진"])
    with (patch("agent.nodes.vision_interviewer.has_valid_openrouter_key", return_value=True),
          patch("agent.nodes.vision_interviewer.get_openrouter_llm", return_value=fake)):
        result = vision_interviewer_node({"user_message": "공원 사진을 찍어 보고 싶어요."})
    fake.with_structured_output.assert_called_once_with(VisionTurnOutput)
    assert result["response_source"] == "openrouter" and result["assistant_reply"] == reply


def test_vision_calls_llm_first_for_multiturn_certificate_chat():
    fake = MagicMock()
    fake.with_structured_output.return_value.invoke.side_effect = [
        VisionTurnOutput(reply="취업에 도움이 되는 자격증을 준비하려 하시는군요. 관심 있는 분야가 있으세요?", keywords=["자격증", "취업"]),
        VisionTurnOutput(
            reply="IT 분야 자격증을 생각하고 계시군요. 정보처리기사나 컴퓨터활용능력처럼 염두에 둔 시험이 있나요?",
            keywords=["IT", "자격증"],
            goals=["IT 관련 자격증 취득"],
        ),
    ]
    with (patch("agent.nodes.vision_interviewer.has_valid_openrouter_key", return_value=True),
          patch("agent.nodes.vision_interviewer.get_openrouter_llm", return_value=fake)):
        t1 = vision_interviewer_node({"user_message": "나는 자격증을 따서 취업을 할거에요"})
        t2 = vision_interviewer_node({"user_message": "저는 it관련 자격증을 따고 싶어요", "messages": t1["messages"]})
    assert t1["response_source"] == "openrouter" and t2["response_source"] == "openrouter"
    assert t1["assistant_reply"] != t2["assistant_reply"]
    assert "IT" in t2["vision_summary"]["keywords"]
    assert fake.with_structured_output.return_value.invoke.call_count == 2


def test_policy_projection_flattens_saved_markup_and_uses_plain_badges():
    rule = next(r for r in get_ontology_store().rules.values() if "자세보조용구" in r["korean_name"])
    detail = policy_detail(rule["inspection_detail"])
    assert "재활의학과, 정형외과" in detail and "지체장애 / 뇌병변장애" in detail
    assert all(marker not in detail for marker in ("**", "<br>", "|", "---"))
    [item] = checklist_for_display([{"title":"[R4 검수필수] 자세보조용구", "detail": rule["inspection_detail"]}])
    assert item["title"] == "받은 뒤 확인(검수)이 필요해요 · 자세보조용구"
    assert plain_badges(["R4 전문의 검수", "R6 사전승인 필수", "R7 대체채널 참고"]) == [
        "받은 뒤 확인(검수)이 필요해요", "비싼 기기라 미리 승인이 필요해요", "이 장애유형은 건강보험 보조기기 지원이 없어요",
    ]
    source = citation_for_display({"program_name":"지원 사업", "page_num":"8", "source_file":"비공개.md",
                                   "excerpt":"**지원 대상**을 확인해요. | 이름 | 값 | | --- | --- |"})
    assert source["summary"] == "지원 대상을 확인해요."
    assert source["page_num"] == "8" and "source_file" not in source


def _webp_width(path: Path) -> int:
    data = path.read_bytes()
    assert data[:4] == b"RIFF" and data[8:12] == b"WEBP"
    at = 12
    while at < len(data) - 8:
        kind = data[at:at + 4]
        length = struct.unpack_from("<I", data, at + 4)[0]
        start = at + 8
        if kind == b"VP8X":
            return 1 + int.from_bytes(data[start + 4:start + 7], "little")
        if kind == b"VP8 ":
            return struct.unpack_from("<H", data, start + 6)[0] & 0x3fff
        if kind == b"VP8L":
            return 1 + (struct.unpack_from("<I", data, start + 1)[0] & 0x3fff)
        at = start + length + (length % 2)
    raise AssertionError(f"No image size in {path.name}")


def test_all_ontori_assets_are_240_pixels_and_loading_respects_reduced_motion():
    names = {"hi", "guide", "think", "idea", "cheer", "fight", *(f"l{i}" for i in range(1, 5)), *(f"s{i}" for i in range(1, 7))}
    assets = list((FRONT / "public/ontori").glob("*.webp"))
    assert {path.stem for path in assets} == names
    assert all(_webp_width(p) == 240 for p in assets)
    assert len(list((ROOT / "docs/온토리").glob("*.png"))) == 17
    component = (FRONT / "src/components/common/Ontori.tsx").read_text()
    assert component.count('alt=""') == 2
    css = (FRONT / "src/styles/tokens.css").read_text()
    assert re.search(r"prefers-reduced-motion: reduce\)[^{]*\{\s*\.ontori-frames img \{ animation: none;", css)


def test_wizard_default_region_budget_controls_and_visible_copy():
    pages = FRONT / "src/pages"
    profile = (pages / "Step01ProfilePage.tsx").read_text()
    assert 'sido: "서울특별시", sigungu: "강북구", code: "11305", center: "강북장애인종합복지관"' in profile
    budget = (pages / "Step01BudgetPage.tsx").read_text()
    assert "PLAN_MONTHS = [1, 2, 3, 4, 5, 6]" in budget and 'aria-pressed={months === m}' in budget
    assert budget.count("${BUDGET_AMOUNT}") == 2 and "전환 비율" not in budget
    badge = (FRONT / "src/components/common/AgentReplySource.tsx").read_text()
    assert 'source !== "openrouter"' in badge and "AI 추천" in badge and "로컬 규칙" not in badge
    for path in pages.glob("*.tsx"):
        # JSX comments and internal property names aren't visible to the user.
        code = re.sub(r"\{\s*/\*.*?\*/\s*\}", "", path.read_text(), flags=re.DOTALL)
        assert not re.search(r"HermiT|\bOWL\b|budget_guard|OpenRouter|온톨로지|\bR[1-8]\b|\.source_file", code), path.name