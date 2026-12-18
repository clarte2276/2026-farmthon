import React, { useEffect, useState } from "react";
import { AlertCircle, Minus, Plus, Sparkles } from "lucide-react";
import { formatWon } from "../api/client";
import { createCounselorShare, finalizePlan, modifyPlan, type AgentResponseSource } from "../api/planable";
import { AgentReplySource } from "../components/common/AgentReplySource";
import { ConfirmModal } from "../components/common/ConfirmModal";
import { LoadingSteps, type ProgressStepItem } from "../components/common/LoadingSteps";
import { OntologyBadge } from "../components/common/OntologyBadge";
import { PlanTabs } from "../components/common/PlanTabs";
import { MobileShell } from "../components/layout/MobileShell";
import { StepHeader } from "../components/layout/StepHeader";
import { hasPendingCosts, itemCostLabel, limitPlanCounts, PENDING_COST_NOTE, SOURCE_TYPE_META, unitCostLabel } from "../planPresentation";
import { usePlanStore } from "../store/usePlanStore";

export const Step05SimulatePage: React.FC = () => {
  const {
    session,
    setSession,
    setStep,
    activePlanIndex,
    setActivePlanIndex,
    simCounts,
    setSimCounts,
    setCounselorBundle,
    setTtsText,
    showToast,
  } = usePlanStore();

  const plans = session?.plans || [];
  const plan = plans[activePlanIndex];
  const targetBudget =
    session?.budget?.target_budget ?? session?.budget?.total_limit ?? 0;

  const [aiRequest, setAiRequest] = useState("");
  const [aiLoading, setAiLoading] = useState(false);
  const [aiReply, setAiReply] = useState<{ text: string; source?: AgentResponseSource } | null>(null);
  const [highlighted, setHighlighted] = useState<number[]>([]);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [finalizing, setFinalizing] = useState(false);
  const [finalizeSteps, setFinalizeSteps] = useState<ProgressStepItem[]>([
    { step: 1, label: "사용자용 모의 이용계획서 만들기", status: "pending" },
    { step: 2, label: "대화 기록과 출처 자료 분석하기", status: "pending" },
    { step: 3, label: "상담사용 보고서 함께 정리하기", status: "pending" },
  ]);
  const busy = aiLoading || finalizing;

  // Initialize local counts if empty
  useEffect(() => {
    if (plan && simCounts.length !== plan.items.length) {
      setSimCounts(plan.items.map((it) => it.count));
    }
  }, [plan, simCounts.length, setSimCounts]);

  const items = plan?.items ?? [];
  const counts = limitPlanCounts(items, simCounts.length === items.length ? simCounts : items.map((item) => item.count));

  const totalCost = items.reduce(
    (sum, it, i) => sum + (it.unit_price ?? 0) * (counts[i] ?? it.count),
    0,
  );
  const remaining = targetBudget - totalCost;
  const overflow = remaining < 0;
  const usagePct = targetBudget > 0 ? Math.min(100, Math.round((totalCost / targetBudget) * 100)) : 0;

  useEffect(() => {
    setTtsText(
      `5단계 시뮬레이션. 횟수를 직접 조정하거나 원하는 변경 사항을 적어 보세요. 현재 남은 예산은 ${
        overflow ? `${formatWon(Math.abs(remaining))} 초과` : formatWon(remaining)
      }이에요.`,
    );
  }, [remaining, overflow, setTtsText]);

  const adjustCount = (idx: number, delta: number) => {
    const next = [...counts];
    next[idx] = Math.max(0, (next[idx] || 0) + delta);
    setSimCounts(limitPlanCounts(items, next));
  };

  const handleAiModify = async (e: React.FormEvent) => {
    e.preventDefault();
    if (!session || !aiRequest.trim() || busy) return;
    setAiLoading(true);
    try {
      const res = await modifyPlan(session.session_id, activePlanIndex, aiRequest.trim(), counts);
      setSession(res.session);
      setAiReply({ text: res.assistant_reply, source: res.response_source });
      setHighlighted(res.plan.last_changed_indices || []);
      setAiRequest("");
      window.setTimeout(() => setHighlighted([]), 3000);
    } catch (err: any) {
      showToast(err?.message || "계획 변경 요청을 처리하지 못했어요.");
    } finally {
      setAiLoading(false);
    }
  };

  const handleConfirmFinalize = async () => {
    if (!session || busy || overflow) return;
    setConfirmOpen(false);
    setFinalizing(true);
    setFinalizeSteps([
      { step: 1, label: "사용자용 모의 이용계획서 만들기", status: "active" },
      { step: 2, label: "대화 기록과 출처 자료 분석하기", status: "pending" },
      { step: 3, label: "상담사용 보고서 함께 정리하기", status: "pending" },
    ]);
    try {
      const res = await finalizePlan(session.session_id, activePlanIndex, counts);
      setSession(res.session);
      setFinalizeSteps([
        { step: 1, label: "사용자용 모의 이용계획서 만들기", status: "done" },
        { step: 2, label: "대화 기록과 출처 자료 분석하기", status: "active" },
        { step: 3, label: "상담사용 보고서 함께 정리하기", status: "pending" },
      ]);
      const counselor = await createCounselorShare(res.session.session_id).catch(() => null);
      if (counselor) {
        setCounselorBundle(counselor.report, counselor.share_code);
      }
      setFinalizeSteps([
        { step: 1, label: "사용자용 모의 이용계획서 만들기", status: "done" },
        { step: 2, label: "대화 기록과 출처 자료 분석하기", status: "done" },
        { step: 3, label: "상담사용 보고서 함께 정리하기", status: "done" },
      ]);
      await new Promise((r) => window.setTimeout(r, 350));
      setStep("6");
    } catch (err: any) {
      showToast(err?.message || "최종 계획 확정 중 문제가 생겼어요.");
    } finally {
      setFinalizing(false);
    }
  };

  if (finalizing) {
    return (
      <MobileShell stepNum={5}>
        <StepHeader
          stepCode="05"
          stepLabel="최종 계획 정리"
          title="계획서를 만들고 있어요"
          subtitle="사용자용 이용계획서와 상담사용 분석 보고서를 함께 준비하고 있어요."
        />
        <LoadingSteps
          variant="jump"
          title="온토리가 계획서를 정리하고 있어요"
          subtitle="완료되면 바로 결과 화면으로 이동해요."
          steps={finalizeSteps}
        />
      </MobileShell>
    );
  }

  if (!plan) {
    return (
      <MobileShell stepNum={5}>
        <p className="text-sm text-muted py-10 text-center">선택된 조합이 없어요. 4단계로 돌아가 주세요.</p>
      </MobileShell>
    );
  }

  return (
    <MobileShell
      stepNum={5}
      footer={
        <div className="flex gap-2">
          <button
            type="button"
            disabled={busy}
            onClick={() => setStep("4")}
            className="touch-btn px-4 rounded-xl border border-line bg-white text-sm font-bold text-ink"
          >
            이전
          </button>
          <button
            type="button"
            disabled={overflow || busy}
            onClick={() => setConfirmOpen(true)}
            className="touch-btn flex-1 rounded-xl bg-pri text-white font-extrabold text-sm shadow-sm disabled:opacity-40"
          >
            {overflow ? "예산을 줄여야 확정할 수 있어요" : "최종 계획 확인 →"}
          </button>
        </div>
      }
    >
      <StepHeader
        stepCode="05"
        stepLabel="시뮬레이션"
        title="계획을 조정해 볼까요?"
        subtitle={`선택한 조합 ${activePlanIndex + 1} (${plan.name})의 횟수를 마음대로 바꿔 보세요.`}
        onBack={busy ? undefined : () => setStep("4")}
      />

      {/* 3 Combination Switcher Tabs */}
      {plans.length > 1 && (
        <PlanTabs
          plans={plans}
          activeIndex={activePlanIndex}
          disabled={busy}
          className="mb-3"
          onSelect={(idx) => {
            if (idx !== activePlanIndex) {
              setActivePlanIndex(idx);
              setAiReply(null);
              setHighlighted([]);
            }
          }}
        />
      )}

      {/* Sticky Budget Status Bar */}
      <div
        className={`sticky sticky-below-header z-20 mb-4 rounded-2xl p-3.5 border shadow-sm transition-colors ${
          overflow ? "bg-dangerBg border-danger/40" : "bg-peach border-acc/35"
        }`}
      >
        <div className="flex items-baseline justify-between text-xs mb-1.5">
          <span className="font-bold text-ink">
            희망 예산 {formatWon(targetBudget)} 중
          </span>
          <span className={`text-base font-black ${overflow ? "text-danger" : "text-trust"}`}>
            {overflow
              ? `${formatWon(Math.abs(remaining))} 초과`
              : `${formatWon(remaining)} 남음`}
          </span>
        </div>
        <div className="w-full h-2 rounded-full bg-white overflow-hidden">
          <div
            className={`h-full rounded-full transition-all ${overflow ? "bg-danger" : "bg-acc"}`}
            style={{ width: `${usagePct}%` }}
          />
        </div>
        {overflow && (
          <div className="mt-2 flex items-center gap-1.5 text-[11px] font-bold text-danger">
            <AlertCircle className="w-3.5 h-3.5 shrink-0" />
            <span>예산을 {formatWon(Math.abs(remaining))} 넘었어요. 횟수를 줄여야 다음으로 넘어갈 수 있어요.</span>
          </div>
        )}
      </div>

      {/* Item Steppers */}
      <section className="space-y-3 mb-5">
        {items.map((it, idx) => {
          const cnt = counts[idx] ?? it.count;
          const isHl = highlighted.includes(idx);
          const increased = counts.map((n, i) => i === idx ? n + 1 : n);
          const canIncrease = limitPlanCounts(items, increased)[idx] > cnt;
          return (
            <div
              key={idx}
              className={`rounded-2xl border p-4 transition-all ${
                isHl ? "bg-mint border-trust ring-2 ring-trust/30" : "bg-white border-line"
              }`}
            >
              <div className="flex items-start justify-between gap-2 mb-2">
                <div>
                  <div className="flex flex-wrap items-center gap-1.5">
                    <span
                      className={`inline-flex items-center px-1.5 py-0.5 rounded-md text-[10px] font-extrabold border ${SOURCE_TYPE_META[it.source_type].badgeClass}`}
                    >
                      {SOURCE_TYPE_META[it.source_type].label}
                    </span>
                    <span className="text-sm font-extrabold text-ink">{it.title}</span>
                  </div>
                  <div className="text-[11px] text-muted mt-0.5">
                    {unitCostLabel(it)}
                  </div>
                </div>
                <div className="text-sm font-extrabold text-pri">
                  {itemCostLabel(it, cnt)}
                </div>
              </div>

              {it.ontology_badges && it.ontology_badges.length > 0 && (
                <div className="flex flex-wrap gap-1 mb-3">
                  {it.ontology_badges.map((b, bi) => (
                    <OntologyBadge key={bi} label={b} />
                  ))}
                </div>
              )}

              {/* Large 48px touch stepper */}
              <div className="flex items-center justify-between gap-3 pt-2 border-t border-line">
                <button
                  type="button"
                  disabled={busy || cnt === 0}
                  onClick={() => adjustCount(idx, -1)}
                  aria-label={`${it.title} 횟수 줄이기`}
                  className="w-12 h-12 rounded-xl border border-line bg-canvas hover:bg-peach grid place-items-center text-ink active:scale-95 transition"
                >
                  <Minus className="w-5 h-5" />
                </button>
                <div className="text-center">
                  <span className="text-lg font-black text-ink">{cnt}</span>
                  <span className="text-xs font-bold text-muted ml-1">{it.unit_label}</span>
                </div>
                <button
                  type="button"
                  disabled={busy || !canIncrease}
                  onClick={() => adjustCount(idx, 1)}
                  aria-label={`${it.title} 횟수 늘리기`}
                  className="w-12 h-12 rounded-xl border border-acc/40 bg-peach hover:bg-acc hover:text-white grid place-items-center text-pri active:scale-95 transition"
                >
                  <Plus className="w-5 h-5" />
                </button>
              </div>
              {!canIncrease && <p className="mt-2 text-[11px] text-muted">{it.count_kind === "mobility" ? "함께 하는 활동 수까지만 넣을 수 있어요." : "더 늘릴 수 없는 횟수예요."}</p>}
            </div>
          );
        })}
      </section>
      {hasPendingCosts(items, counts) && <p className="mb-4 text-xs text-muted">{PENDING_COST_NOTE}</p>}

      {/* Natural Language Modification Box */}
      <section className="rounded-2xl bg-canvas border border-line p-4">
        <div className="mb-2 flex flex-wrap items-center gap-x-2 gap-y-1.5 text-xs font-extrabold text-pri">
          <div className="flex items-center gap-1.5">
            <Sparkles className="w-4 h-4 shrink-0" />
            <span>원하는 변경을 말로 요청해 보세요</span>
          </div>
          <AgentReplySource source={aiReply?.source} />
        </div>
        <form onSubmit={handleAiModify} className="flex gap-2">
          <input
            type="text"
            value={aiRequest}
            onChange={(e) => setAiRequest(e.target.value)}
            disabled={busy}
            placeholder="예) 정보처리기사 자격증 추가해 줘"
            className="touch-btn flex-1 px-3 py-2.5 rounded-xl border border-line bg-white text-xs text-ink"
          />
          <button
            type="submit"
            disabled={busy || !aiRequest.trim()}
            className="touch-btn px-4 rounded-xl bg-ink text-white text-xs font-extrabold disabled:opacity-40"
          >
            {aiLoading ? "조정 중..." : "보내기"}
          </button>
        </form>
        {aiReply && (
          <div className="mt-2.5 text-xs text-trust bg-mint border border-trust/25 rounded-xl px-3 py-2 font-semibold">
            <p>{aiReply.text}</p>
          </div>
        )}
      </section>

      <ConfirmModal
        open={confirmOpen}
        title={`조합 ${activePlanIndex + 1}로 확정하시겠습니까?`}
        description="지원받기 전에 확인할 일과 참고한 안내를 담은 모의 이용계획서를 만들어요."
        confirmLabel="모의계획서 만들기"
        loading={finalizing}
        onCancel={() => setConfirmOpen(false)}
        onConfirm={handleConfirmFinalize}
      />
    </MobileShell>
  );
};
