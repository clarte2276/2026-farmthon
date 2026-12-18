"""Server-side 4-voucher eligibility filter and personal budget calculator (grounded in docs/planable.html)."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, List, Optional, Tuple

from agent.ontology_store import normalize_disability_code
from agent.plan_rules import FIXED_CONVERSION_RATIO, plan_months

# Official MOHW activity support tiers (1~15구간) from docs/planable.html
ACTIVITY_TIERS: List[Dict[str, Any]] = [
    {"index": 0, "tier": "1구간", "score_range": "종합점수 465점 이상", "monthly_krw": 8293000},
    {"index": 1, "tier": "2구간", "score_range": "종합점수 435점 이상 465점 미만", "monthly_krw": 7774000},
    {"index": 2, "tier": "3구간", "score_range": "종합점수 405점 이상 435점 미만", "monthly_krw": 7257000},
    {"index": 3, "tier": "4구간", "score_range": "종합점수 375점 이상 405점 미만", "monthly_krw": 6739000},
    {"index": 4, "tier": "5구간", "score_range": "종합점수 345점 이상 375점 미만", "monthly_krw": 6221000},
    {"index": 5, "tier": "6구간", "score_range": "종합점수 315점 이상 345점 미만", "monthly_krw": 5703000},
    {"index": 6, "tier": "7구간", "score_range": "종합점수 285점 이상 315점 미만", "monthly_krw": 5181000},
    {"index": 7, "tier": "8구간", "score_range": "종합점수 255점 이상 285점 미만", "monthly_krw": 4665000},
    {"index": 8, "tier": "9구간", "score_range": "종합점수 225점 이상 255점 미만", "monthly_krw": 4148000},
    {"index": 9, "tier": "10구간", "score_range": "종합점수 195점 이상 225점 미만", "monthly_krw": 3629000},
    {"index": 10, "tier": "11구간", "score_range": "종합점수 165점 이상 195점 미만", "monthly_krw": 3112000},
    {"index": 11, "tier": "12구간", "score_range": "종합점수 135점 이상 165점 미만", "monthly_krw": 2593000},
    {"index": 12, "tier": "13구간", "score_range": "종합점수 105점 이상 135점 미만", "monthly_krw": 2076000},
    {"index": 13, "tier": "14구간", "score_range": "종합점수 75점 이상 105점 미만", "monthly_krw": 1558000},
    {"index": 14, "tier": "15구간", "score_range": "종합점수 42점 이상 75점 미만", "monthly_krw": 1040000, "notice": "공식 출처에 따라 1,040,000원 / 1,004,000원 차이 확인 필요"},
]

DAY_ACTIVITY_OPTIONS: List[Dict[str, Any]] = [
    {"id": "기본형", "label": "기본형 (월 132시간)", "hours": 132, "ref_monthly_krw": 2279640},
    {"id": "확장형", "label": "확장형 (월 176시간)", "hours": 176, "ref_monthly_krw": 3039520, "notice": "활동지원 동시 이용 시 월 22시간 차감"},
]

AFTER_SCHOOL_OPTION: Dict[str, Any] = {
    "id": "방과후",
    "label": "월 66시간",
    "hours": 66,
    "ref_monthly_krw": 1139820,
}

REHAB_OPTIONS: List[Dict[str, Any]] = [
    {"id": "다형", "label": "다형 (생계·의료급여 수급자)", "monthly_krw": 260000},
    {"id": "가형", "label": "가형 (차상위계층)", "monthly_krw": 240000},
    {"id": "나형", "label": "나형 (기준중위소득 65% 이하)", "monthly_krw": 220000},
    {"id": "라형", "label": "라형 (기준중위소득 65% 초과 120% 이하)", "monthly_krw": 200000},
    {"id": "마형", "label": "마형 (기준중위소득 120% 초과 180% 이하)", "monthly_krw": 180000},
]

DEV_DISABILITY_CODES = {"D13", "D14", "D99"}
REHAB_DISABILITY_CODES = {"D02", "D03", "D04", "D05", "D13", "D14", "D99"}


KST = timezone(timedelta(hours=9))


def compute_age(birth_date_str: str) -> Optional[int]:
    if not birth_date_str:
        return None
    try:
        born = date.fromisoformat(birth_date_str)
    except ValueError:
        return None
    today = datetime.now(KST).date()
    if born.isoformat() != birth_date_str or born > today:
        return None
    return today.year - born.year - ((today.month, today.day) < (born.month, born.day))


def get_eligible_vouchers(age: Optional[int], disability_codes: List[str]) -> Dict[str, Dict[str, Any]]:
    codes = {normalize_disability_code(c) for c in disability_codes if c and c != "D00"}
    if age is None or not codes:
        return {
            vid: {"eligible": False, "reason": "생년월일과 등록 장애유형을 먼저 입력해 주세요."}
            for vid in ("activity", "day", "after", "rehab")
        }
    has_dev = bool(codes & DEV_DISABILITY_CODES)
    has_rehab = bool(codes & REHAB_DISABILITY_CODES)

    def check_act() -> Tuple[bool, str]:
        if 6 <= age < 65:
            return True, "자격 충족"
        if age >= 65:
            return False, "만 65세 이상은 65세 도래자 예외 요건 확인이 필요해요"
        return False, "만 6세 이상부터 이용할 수 있어요"

    def check_day() -> Tuple[bool, str]:
        if 18 <= age < 65 and has_dev:
            return True, "자격 충족"
        return False, "만 18세~64세 발달장애인(지적·자폐성) 대상이에요"

    def check_after() -> Tuple[bool, str]:
        if 6 <= age < 18 and has_dev:
            return True, "자격 충족"
        return False, "만 6세~17세 발달장애인(지적·자폐성) 대상이에요"

    def check_rehab() -> Tuple[bool, str]:
        if age < 18 and has_rehab:
            return True, "자격 충족"
        return False, "만 18세 미만 해당 장애유형 대상이에요"

    results = {}
    for vid, fn in (
        ("activity", check_act),
        ("day", check_day),
        ("after", check_after),
        ("rehab", check_rehab),
    ):
        ok, reason = fn()
        results[vid] = {"eligible": ok, "reason": reason}
    return results


def resolve_voucher_amount(v: Dict[str, Any]) -> Tuple[Optional[int], List[Dict[str, str]]]:
    vid = v.get("id")
    mode = v.get("mode", "ref")
    opt = str(v.get("option") or "")
    manual = v.get("manual_amount")
    warns: List[Dict[str, str]] = []

    if mode == "unknown":
        return None, warns
    if mode == "manual" or opt == "manual":
        return (int(manual) if manual and int(manual) > 0 else None), warns

    if vid == "activity":
        idx: Optional[int] = None
        if opt.isascii() and opt.isdecimal():
            idx = int(opt)
        elif opt.endswith("구간") and opt[:-2].isascii() and opt[:-2].isdecimal():
            idx = int(opt[:-2]) - 1
        if idx is not None and 0 <= idx < len(ACTIVITY_TIERS):
            if idx == 14:
                warns.append({
                    "code": "VOUCHER_ACT_15_DIFF",
                    "level": "info",
                    "title": "활동지원 15구간 금액 출처 차이 안내",
                    "message": "활동지원 15구간은 출처에 따라 1,040,000원 / 1,004,000원 차이가 있어 통지서 금액을 확인해 주세요.",
                })
            return ACTIVITY_TIERS[idx]["monthly_krw"], warns
        return None, warns

    if vid == "day":
        for d in DAY_ACTIVITY_OPTIONS:
            if d["id"] == opt:
                return d["ref_monthly_krw"], warns
        return None, warns

    if vid == "after":
        return AFTER_SCHOOL_OPTION["ref_monthly_krw"], warns

    if vid == "rehab":
        for r in REHAB_OPTIONS:
            if r["id"] == opt:
                return r["monthly_krw"], warns
        return None, warns

    return None, warns


def calculate_budget_from_request(
    vouchers: List[Dict[str, Any]],
    months: int,
    target_budget: Optional[int],
    target_pct: Optional[int],
    age: Optional[int],
    disability_codes: List[str],
) -> Dict[str, Any]:
    eligibility = get_eligible_vouchers(age, disability_codes)
    warnings: List[Dict[str, str]] = []
    normalized_vouchers: List[Dict[str, Any]] = []

    selected_ids = set()
    monthly_total = 0
    unknown_count = 0

    for raw in vouchers:
        v = dict(raw)
        if not v.get("selected", True):
            continue
        vid = v.get("id")
        if vid in eligibility and not eligibility[vid]["eligible"]:
            warnings.append({
                "code": f"INELIGIBLE_{vid.upper()}",
                "level": "warning",
                "title": "바우처 자격 조건 미충족 제외",
                "message": f"{eligibility[vid]['reason']} (합계에서 제외되었어요.)",
            })
            continue
        v["eligible"] = True
        amt, v_warns = resolve_voucher_amount(v)
        warnings.extend(v_warns)
        if amt is None:
            unknown_count += 1
        else:
            monthly_total += amt
        selected_ids.add(vid)
        v["resolved_monthly_krw"] = amt
        normalized_vouchers.append(v)

    # Check Day Activity (확장형) + Activity Support overlap warning
    for v in normalized_vouchers:
        if v.get("id") == "day" and v.get("option") == "확장형" and "activity" in selected_ids:
            warnings.append({
                "code": "VOUCHER_DAY_DEDUCTION",
                "level": "warning",
                "title": "활동지원 22시간 차감 안내",
                "message": "주간활동 확장형과 활동지원서비스를 함께 이용하면 활동지원 월 22시간이 차감돼요.",
            })

    months = plan_months({"months": months})
    monthly_limit = monthly_total * FIXED_CONVERSION_RATIO // 100
    total_limit = monthly_limit * months

    eff_pct = target_pct if target_pct is not None else 80
    if target_budget is None:
        eff_target = total_limit * eff_pct // 100
    else:
        eff_target = max(0, min(target_budget, total_limit))
        if target_pct is None and total_limit:
            eff_pct = max(10, (eff_target * 100 + total_limit // 2) // total_limit)

    return {
        "vouchers": normalized_vouchers,
        "eligibility": eligibility,
        "monthly_voucher_total": monthly_total,
        "unknown_voucher_count": unknown_count,
        "conversion_ratio": FIXED_CONVERSION_RATIO,
        "months": months,
        "monthly_limit": monthly_limit,
        "total_limit": total_limit,
        "target_budget": eff_target,
        "target_pct": eff_pct,
        "warnings": warnings,
    }


def get_vouchers_metadata() -> Dict[str, Any]:
    return {
        "activity_tiers": ACTIVITY_TIERS,
        "day_activity_options": DAY_ACTIVITY_OPTIONS,
        "after_school_option": AFTER_SCHOOL_OPTION,
        "rehab_options": REHAB_OPTIONS,
        "eligibility_rules": [
            {"id": "activity", "name": "장애인 활동지원서비스", "rule": "만 6세 이상 ~ 만 65세 미만 등록 장애인"},
            {"id": "day", "name": "발달장애인 주간활동서비스", "rule": "만 18세 이상 ~ 만 65세 미만 지적·자폐성 장애인"},
            {"id": "after", "name": "청소년 발달장애인 방과후활동서비스", "rule": "만 6세 이상 ~ 만 18세 미만 지적·자폐성 장애인"},
            {"id": "rehab", "name": "발달재활서비스", "rule": "만 18세 미만 뇌병변·지적·자폐·시각·청각·언어 장애인"},
        ],
    }
