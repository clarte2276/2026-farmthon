import React, { useEffect, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  AlertTriangle,
  BookOpen,
  CheckCircle2,
  Copy,
  Mail,
  Printer,
  RotateCcw,
  Share2,
  SlidersHorizontal,
} from "lucide-react";
import { formatWon } from "../api/client";
import { fetchDisabilities } from "../api/meta";
import { fetchExportText } from "../api/planable";
import { OntologyBadge } from "../components/common/OntologyBadge";
import { MobileShell } from "../components/layout/MobileShell";
import { StepHeader } from "../components/layout/StepHeader";
import { usePlanStore } from "../store/usePlanStore";

const VOUCHER_SHORT_NAMES: Record<string, string> = {
  activity: "활동지원",
  day: "주간활동",
  after: "방과후활동",
  rehab: "발달재활",
};

export const Step06FinalPlanPage: React.FC = () => {
  const { session, activePlanIndex, setStep, resetSession, setTtsText, showToast } = usePlanStore();
  const [exportText, setExportText] = useState("");
  const [showFallbackCopy, setShowFallbackCopy] = useState(false);
  const disabilitiesQuery = useQuery({ queryKey: ["meta-disabilities"], queryFn: fetchDisabilities });

  const plan = session?.plans[activePlanIndex] || session?.plans[0];
  const prof = session?.profile;
  const budget = session?.budget || {};
  const onto = session?.ontology_context || {};
  const checklist = session?.policy_checklist || [];
  const citations = session?.policy_citations || [];

  const disabilityDisplay = useMemo(() => {
    const map = new Map((disabilitiesQuery.data?.disabilities || []).map((d) => [d.code, d.korean_name]));
    const codes = [prof?.primary_disability, ...(prof?.secondary_disabilities || [])].filter(Boolean) as string[];
    if (codes.length === 0) return "미입력";
    return codes.map((c) => map.get(c) || c).join(", ");
  }, [disabilitiesQuery.data, prof?.primary_disability, prof?.secondary_disabilities]);

  const voucherDisplay = useMemo(() => {
    const selected = (budget.vouchers || []).filter((v) => v.selected !== false);
    if (selected.length === 0) return "미선택";
    return selected
      .map((v) => {
        const label = VOUCHER_SHORT_NAMES[v.id] || v.id;
        if (v.mode === "manual" || v.option === "manual") return `${label} 직접 입력`;
        if (v.mode === "unknown") return `${label} 금액 미확인`;
        if (v.id === "activity" && /^\d+$/.test(v.option || "")) {
          return `${label} ${Number(v.option) + 1}구간`;
        }
        return `${label} ${v.option || "월 66시간"}`.trim();
      })
      .join(", ");
  }, [budget.vouchers]);

  useEffect(() => {
    if (session?.session_id) {
      fetchExportText(session.session_id)
        .then((res) => setExportText(res.text))
        .catch(() => {});
    }
  }, [session?.session_id, activePlanIndex, plan?.total_cost]);

  useEffect(() => {
    if (plan) {
      setTtsText(
        `6단계 최종 결정. 플랜에이블 개인예산 모의 이용계획서가 완성되었어요. 총 사용 예정 금액은 ${formatWon(plan.total_cost)}이고 남은 예산은 ${formatWon(plan.remaining_budget)}이에요. 아래 온톨로지 규정 체크리스트를 꼭 확인해 주세요.`,
      );
    }
  }, [plan, setTtsText]);

  const fullShareText = useMemo(() => {
    const shareUrl = session?.share_code
      ? `${window.location.origin}/shared/${session.share_code}`
      : "";
    return shareUrl ? `${exportText}\n\n공유 링크: ${shareUrl}` : exportText;
  }, [exportText, session?.share_code]);

  const handleCopyShare = async () => {
    try {
      await navigator.clipboard.writeText(fullShareText);
      showToast("카카오톡·메신저에 붙여넣을 수 있도록 복사했어요!");
    } catch {
      setShowFallbackCopy(true);
    }
  };

  const handleEmailShare = () => {
    const subject = encodeURIComponent("플랜에이블 개인예산 모의 이용계획서");
    const body = encodeURIComponent(fullShareText);
    window.location.href = `mailto:?subject=${subject}&body=${body}`;
  };

  if (!session || !plan) {
    return (
      <MobileShell stepNum={6}>
        <p className="text-sm text-muted text-center py-10">확정된 계획이 아직 없어요.</p>
      </MobileShell>
    );
  }

  const today = new Date().toLocaleDateString("ko-KR", { timeZone: "Asia/Seoul" });
  const targetBudget = budget.target_budget ?? budget.total_limit ?? 0;

  return (
    <MobileShell
      stepNum={6}
      footer={
        <div className="space-y-2">
          <div className="grid grid-cols-3 gap-2">
            <button
              type="button"
              onClick={handleEmailShare}
              className="touch-btn rounded-xl border border-line bg-white text-xs font-extrabold text-ink inline-flex items-center justify-center gap-1"
            >
              <Mail className="w-3.5 h-3.5 text-pri" /> 이메일
            </button>
            <button
              type="button"
              onClick={handleCopyShare}
              className="touch-btn rounded-xl border border-acc/40 bg-peach text-xs font-extrabold text-pri inline-flex items-center justify-center gap-1"
            >
              <Share2 className="w-3.5 h-3.5" /> 카톡 복사
            </button>
            <button
              type="button"
              onClick={() => window.print()}
              className="touch-btn rounded-xl border border-line bg-white text-xs font-extrabold text-ink inline-flex items-center justify-center gap-1"
            >
              <Printer className="w-3.5 h-3.5 text-trust" /> 인쇄/PDF
            </button>
          </div>
          <p className="text-[11px] text-muted">
            이메일·카톡에는 장애유형 등이 담긴 요약이 포함돼요. 링크는 받은 사람이 볼 수 있어요.
          </p>
          <div className="grid grid-cols-2 gap-2">
            <button
              type="button"
              onClick={() => setStep("5")}
              className="touch-btn rounded-xl border border-line bg-canvas text-xs font-bold text-ink inline-flex items-center justify-center gap-1"
            >
              <SlidersHorizontal className="w-3.5 h-3.5" /> 계획 수정
            </button>
            <button
              type="button"
              onClick={() => resetSession()}
              className="touch-btn rounded-xl bg-ink text-white text-xs font-bold inline-flex items-center justify-center gap-1"
            >
              <RotateCcw className="w-3.5 h-3.5" /> 처음으로
            </button>
          </div>
        </div>
      }
    >
      <StepHeader
        stepCode="06"
        stepLabel="최종 결정"
        title="이용계획을 확인해 주세요"
        subtitle="온톨로지 검증과 정책 원문 출처가 담긴 나만의 모의 이용계획서예요."
        onBack={() => setStep("5")}
      />

      {/* Official Plan Document Card */}
      <article className="rounded-2xl border-2 border-pri/25 bg-white p-4 shadow-sm mb-4">
        <div className="flex items-start justify-between gap-2 pb-3 border-b border-line">
          <div>
            <span className="text-[11px] font-extrabold text-pri">
              플랜에이블 개인예산 모의 이용계획서
            </span>
            <h2 className="text-base font-black text-ink mt-0.5">{plan.name}</h2>
          </div>
          <span className="text-[11px] text-muted shrink-0">{today}</span>
        </div>

        {/* User summary grid */}
        <dl className="grid grid-cols-2 gap-y-2 gap-x-3 text-xs py-3 border-b border-line">
          <div>
            <dt className="text-muted text-[11px]">이용자</dt>
            <dd className="font-bold text-ink">
              {prof?.age != null ? `만 ${prof.age}세` : "미입력"} · {prof?.sido} {prof?.sigungu}
            </dd>
          </div>
          <div>
            <dt className="text-muted text-[11px]">복지관</dt>
            <dd className="font-bold text-ink">{prof?.welfare_center || "미등록"}</dd>
          </div>
          <div>
            <dt className="text-muted text-[11px]">등록 장애</dt>
            <dd className="font-bold text-ink">
              {disabilityDisplay} ({prof?.severity})
            </dd>
          </div>
          <div>
            <dt className="text-muted text-[11px]">계획 기간 · 전환</dt>
            <dd className="font-bold text-ink">
              {budget.months || 6}개월 · {budget.conversion_ratio || 20}%
            </dd>
          </div>
          <div className="col-span-2">
            <dt className="text-muted text-[11px]">이용 바우처</dt>
            <dd className="font-bold text-ink">{voucherDisplay}</dd>
          </div>
        </dl>

        {/* Ontology region status badges */}
        <div className="flex flex-wrap gap-1.5 py-2.5 border-b border-line">
          {onto.is_pilot_2026_r1 ? (
            <OntologyBadge label="R1 2026 개인예산 시범지역" />
          ) : (
            <OntologyBadge label="비시범지역 모의체험" />
          )}
          {onto.is_pilot_beneficiary_r8 && <OntologyBadge label="R8 시범수급자 대상" />}
          {Array.isArray(onto.coverage_gap_disabilities) &&
            onto.coverage_gap_disabilities.length > 0 && (
              <OntologyBadge label="R7 건보 사각지대 안내" />
            )}
          {session.share_code && (
            <span className="inline-flex items-center px-2 py-0.5 rounded-full text-[11px] font-bold bg-canvas border border-line text-muted">
              공유코드: {session.share_code}
            </span>
          )}
        </div>

        {/* Final items table */}
        <div className="py-3 border-b border-line space-y-2.5">
          {plan.items
            .filter((it) => it.count > 0)
            .map((it, idx) => (
              <div key={idx} className="flex items-start justify-between gap-2 text-xs">
                <div>
                  <span className="font-bold text-ink">{it.title}</span>
                  <span className="text-muted ml-1.5">
                    {it.count}
                    {it.unit_label}
                  </span>
                </div>
                <span className="font-extrabold text-ink shrink-0">
                  {formatWon(it.unit_price * it.count)}
                </span>
              </div>
            ))}
        </div>

        {/* Totals */}
        <div className="pt-3 space-y-1.5 text-xs">
          <div className="flex justify-between">
            <span className="text-muted">총 사용 예정</span>
            <span className="text-base font-black text-pri">{formatWon(plan.total_cost)}</span>
          </div>
          <div className="flex justify-between">
            <span className="text-muted">희망 예산 (전환 한도 {formatWon(budget.total_limit)})</span>
            <span className="font-bold text-ink">{formatWon(targetBudget)}</span>
          </div>
          <div className="flex justify-between">
            <span className="text-muted">남은 예산</span>
            <span className="font-extrabold text-trust">{formatWon(targetBudget - plan.total_cost)}</span>
          </div>
        </div>

        <p className="mt-3 pt-2.5 border-t border-dashed border-line text-[11px] text-muted text-center">
          ※ 모의계획이며 실제 신청이 아닙니다.
        </p>
      </article>

      {/* Ontology Regulatory Checklist (R1/R4/R5/R6/R7/R8) */}
      {checklist.length > 0 && (
        <section className="mb-4">
          <h3 className="text-xs font-extrabold text-ink mb-2">
            온톨로지 기반 행정 체크리스트 (HermiT 추론)
          </h3>
          <div className="space-y-2">
            {checklist.map((item, idx) => {
              const cls =
                item.severity === "error"
                  ? "bg-dangerBg border-danger/30 text-danger"
                  : item.severity === "warning"
                    ? "bg-amber-50 border-amber-300 text-amber-900"
                    : item.severity === "success"
                      ? "bg-mint border-trust/30 text-trust"
                      : "bg-canvas border-line text-ink";
              return (
                <div key={idx} className={`rounded-2xl border p-3.5 text-xs ${cls}`}>
                  <div className="flex items-start gap-2">
                    {item.severity === "success" ? (
                      <CheckCircle2 className="w-4 h-4 shrink-0 mt-0.5" />
                    ) : (
                      <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
                    )}
                    <div>
                      <div className="font-extrabold">{item.title}</div>
                      <p className="mt-1 opacity-90 leading-relaxed text-ink/85">{item.detail}</p>
                    </div>
                  </div>
                </div>
              );
            })}
          </div>
        </section>
      )}

      {/* Policy Citations */}
      {citations.length > 0 && (
        <section className="mb-4 rounded-2xl border border-line bg-canvas p-4">
          <div className="flex items-center gap-1.5 text-xs font-extrabold text-trust mb-2">
            <BookOpen className="w-4 h-4" />
            <span>참고 정책·지침 원문 출처 ({citations.length}건)</span>
          </div>
          <ul className="space-y-2 text-[11px] text-ink/85">
            {citations.slice(0, 4).map((c, i) => (
              <li key={i} className="bg-white rounded-xl p-2.5 border border-line">
                <div className="font-bold text-ink">
                  {c.program_name} (p.{c.page_num}) — {c.section_title}
                </div>
                <div className="text-muted mt-0.5 truncate">{c.source_file}</div>
              </li>
            ))}
          </ul>
        </section>
      )}

      {/* Fallback manual copy box if clipboard permission denied */}
      {showFallbackCopy && (
        <div className="no-print mb-4 rounded-2xl border border-acc bg-peach p-3">
          <div className="flex items-center justify-between text-xs font-bold text-pri mb-1.5">
            <span className="inline-flex items-center gap-1">
              <Copy className="w-3.5 h-3.5" /> 아래 내용을 길게 눌러 복사해 주세요
            </span>
          </div>
          <textarea
            readOnly
            rows={6}
            value={fullShareText}
            className="w-full rounded-xl border border-line bg-white p-2 text-xs text-ink"
          />
        </div>
      )}
    </MobileShell>
  );
};
