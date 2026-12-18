import React, { useEffect, useRef, useState } from "react";
import { ChevronDown, ChevronUp, Info, MapPin, RefreshCw, Sparkles } from "lucide-react";
import { formatWon } from "../api/client";
import { composePlans, getSession, type AgentResponseSource } from "../api/planable";
import { AgentReplySource } from "../components/common/AgentReplySource";
import { DonutBudgetChart } from "../components/common/DonutBudgetChart";
import { LoadingSteps, type ProgressStepItem } from "../components/common/LoadingSteps";
import { LocalProgramList } from "../components/common/LocalProgramList";
import { Ontori } from "../components/common/Ontori";
import { OntologyBadge } from "../components/common/OntologyBadge";
import { PlanTabs } from "../components/common/PlanTabs";
import { MobileShell } from "../components/layout/MobileShell";
import { StepHeader } from "../components/layout/StepHeader";
import { hasPendingCosts, itemCostLabel, PENDING_COST_NOTE, SOURCE_TYPE_META } from "../planPresentation";
import { usePlanStore } from "../store/usePlanStore";

export const Step04PlansPage: React.FC = () => {
  const {
    session,
    setSession,
    setStep,
    selectedCandidateIds,
    activePlanIndex,
    setActivePlanIndex,
    setTtsText,
    showToast,
  } = usePlanStore();

  const inFlight = useRef(false);
  const [loading, setLoading] = useState(false);
  const [source, setSource] = useState<AgentResponseSource>();
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [expandedItemIdx, setExpandedItemIdx] = useState<number | null>(null);
  const [steps, setSteps] = useState<ProgressStepItem[]>([
    { step: 1, label: "고른 활동 정리하기", status: "active" },
    { step: 2, label: "활동에 맞는 횟수 정하기", status: "pending" },
    { step: 3, label: "조합 3가지 만들기", status: "pending" },
  ]);

  const plans = session?.plans || [];
  const targetBudget =
    session?.budget?.target_budget ?? session?.budget?.total_limit ?? 0;
  const regionLabel = [session?.profile?.sido, session?.profile?.sigungu].filter(Boolean).join(" ");

  const runCompose = async () => {
    if (!session || inFlight.current) return;
    const ids =
      selectedCandidateIds.length > 0
        ? selectedCandidateIds
        : session.candidates.slice(0, 3).map((c) => c.id);
    if (ids.length === 0) {
      setStep("3");
      return;
    }

    inFlight.current = true;
    setLoading(true);
    setSource(undefined);
    setErrorMsg(null);
    setSteps([
      { step: 1, label: "고른 활동 정리하기", status: "done" },
      { step: 2, label: "활동에 맞는 횟수 정하기", status: "active" },
      { step: 3, label: "조합 3가지 만들기", status: "pending" },
    ]);

    try {
      const composed = await composePlans(session.session_id, ids);
      setSource(composed.response_source);
      setSteps([
        { step: 1, label: "고른 활동 정리하기", status: "done" },
        { step: 2, label: "활동에 맞는 횟수 정하기", status: "done" },
        { step: 3, label: "조합 3가지 만들기", status: "done" },
      ]);
      const refreshed = await getSession(session.session_id);
      setSession(refreshed);
      setActivePlanIndex(0);
    } catch (err: any) {
      setErrorMsg(err?.message || "계획 조합을 만드는 중 오류가 생겼어요.");
      showToast(err?.message || "조합 생성 실패");
    } finally {
      inFlight.current = false;
      setLoading(false);
    }
  };

  useEffect(() => {
    // Re-compose if plans are empty, selection changed, or budget changed since plans were built
    const prevSel = (session?.selected_candidate_ids || []).join(",");
    const curSel = selectedCandidateIds.join(",");
    const planBudget = plans[0] ? plans[0].total_cost + plans[0].remaining_budget : 0;
    const budgetChanged = plans.length > 0 && planBudget !== targetBudget;
    if (session && (plans.length === 0 || budgetChanged || (curSel && curSel !== prevSel))) {
      runCompose();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [session?.session_id, targetBudget]);

  const active = plans[activePlanIndex] || plans[0];

  useEffect(() => {
    if (active) {
      setTtsText(
        `4단계 세부 계획 조합 비교. ${active.name}. ${active.description} 총 사용 예정액은 ${formatWon(active.total_cost)}이에요.`,
      );
    }
  }, [active, setTtsText]);

  return (
    <MobileShell
      stepNum={4}
      footer={
        !loading && !errorMsg &&
        active && (
          <div className="flex gap-2">
            <button
              type="button"
              onClick={() => setStep("3")}
              className="touch-btn px-4 rounded-xl border border-line bg-white text-sm font-bold text-ink"
            >
              후보 다시 고르기
            </button>
            <button
              type="button"
              onClick={() => setStep("5")}
              className="touch-btn flex-1 rounded-xl bg-pri text-white font-extrabold text-sm shadow-sm"
            >
              예산 조정하기 →
            </button>
          </div>
        )
      }
    >
      <StepHeader
        stepCode="04"
        stepLabel="세부 계획 조합 비교"
        title="어울리는 조합을 비교해 보세요"
        subtitle="활동에 맞는 횟수로 만든 세 가지 조합을 비교해 보세요."
        onBack={loading ? undefined : () => setStep("3")}
      />

      {loading ? (
        <LoadingSteps
          title="3가지 조합을 만들고 있어요"
          subtitle="횟수와 금액이 알맞은지 확인하고 있어요."
          steps={steps}
        />
      ) : errorMsg ? (
        <div className="my-8 rounded-2xl border border-danger/30 bg-dangerBg p-5 text-center">
          <p className="text-sm font-bold text-danger">{errorMsg}</p>
          <button
            type="button"
            onClick={runCompose}
            className="touch-btn mt-4 px-5 rounded-xl bg-pri text-white text-xs font-extrabold inline-flex items-center gap-1.5"
          >
            <RefreshCw className="w-3.5 h-3.5" /> 다시 만들기
          </button>
        </div>
      ) : active ? (
        <div className="space-y-4">
          <div className="no-print flex items-center gap-2">
            <Ontori pose="cheer" className="h-12 w-10 shrink-0" />
            <AgentReplySource source={source} />
          </div>
          {/* 3 Combination Tabs */}
          <PlanTabs
            plans={plans}
            activeIndex={activePlanIndex}
            onSelect={(idx) => {
              setActivePlanIndex(idx);
              setExpandedItemIdx(null);
            }}
          />

          {/* Plan summary header */}
          <div className="rounded-2xl bg-peach/70 border border-acc/30 p-4">
            <h2 className="text-base font-extrabold text-pri">{active.name}</h2>
            <p className="text-xs text-ink/80 mt-1">{active.description}</p>
          </div>

          {/* Donut Budget Chart */}
          <DonutBudgetChart used={active.total_cost} target={targetBudget} />

          {/* Items breakdown */}
          <section className="rounded-2xl border border-line bg-white p-4">
            <div className="flex items-center justify-between mb-3">
              <h3 className="text-xs font-extrabold text-ink">이렇게 이용해요</h3>
              <span className="text-[11px] text-muted">활동을 누르면 지역 프로그램이 열려요</span>
            </div>
            <div className="space-y-3">
              {active.items.map((it, idx) => {
                const isActivity = it.source_type === "activity";
                const isOpen = expandedItemIdx === idx;
                const progCount = it.local_programs?.length || 0;
                return (
                  <div
                    key={idx}
                    className="pb-3 border-b border-line last:border-b-0 last:pb-0"
                  >
                    {isActivity && progCount > 0 ? (
                      <button
                        type="button"
                        aria-expanded={isOpen}
                        onClick={() => setExpandedItemIdx(isOpen ? null : idx)}
                        className="w-full text-left"
                      >
                        <div className="flex items-start justify-between gap-2">
                          <div className="min-w-0">
                            <div className="flex flex-wrap items-center gap-1.5">
                              <span
                                className={`inline-flex items-center px-1.5 py-0.5 rounded-md text-[10px] font-extrabold border ${SOURCE_TYPE_META[it.source_type].badgeClass}`}
                              >
                                {SOURCE_TYPE_META[it.source_type].label}
                              </span>
                              <span className="text-sm font-extrabold text-ink">{it.title}</span>
                            </div>
                            <div className="text-[11px] text-muted mt-0.5">
                              {it.unit_price != null && it.unit_price > 0
                                ? `${formatWon(it.unit_price)} × ${it.count}${it.unit_label}`
                                : `${it.count}${it.unit_label}`}
                            </div>
                          </div>
                          <div className="text-right shrink-0">
                            <div className="text-sm font-extrabold text-pri">
                              {itemCostLabel(it, it.count)}
                            </div>
                            <span className="inline-flex items-center gap-0.5 text-[10px] font-bold text-trust mt-0.5">
                              <MapPin className="w-3 h-3" />
                              지역 프로그램 {progCount}건
                              {isOpen ? <ChevronUp className="w-3 h-3" /> : <ChevronDown className="w-3 h-3" />}
                            </span>
                          </div>
                        </div>
                      </button>
                    ) : (
                      <div className="flex items-start justify-between gap-2">
                        <div className="min-w-0">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span
                              className={`inline-flex items-center px-1.5 py-0.5 rounded-md text-[10px] font-extrabold border ${SOURCE_TYPE_META[it.source_type].badgeClass}`}
                            >
                              {SOURCE_TYPE_META[it.source_type].label}
                            </span>
                            <span className="text-sm font-extrabold text-ink">{it.title}</span>
                          </div>
                          <div className="text-[11px] text-muted mt-0.5">
                            {it.unit_price != null && it.unit_price > 0
                              ? `${formatWon(it.unit_price)} × ${it.count}${it.unit_label}`
                              : `${it.count}${it.unit_label}`}
                          </div>
                        </div>
                        <div className="text-sm font-extrabold text-pri shrink-0">
                          {itemCostLabel(it, it.count)}
                        </div>
                      </div>
                    )}
                    {it.ontology_badges && it.ontology_badges.length > 0 && (
                      <div className="flex flex-wrap gap-1 mt-1.5">
                        {it.ontology_badges.map((b, bi) => (
                          <OntologyBadge key={bi} label={b} />
                        ))}
                      </div>
                    )}
                    {isActivity && progCount > 0 && isOpen && (
                      <LocalProgramList programs={it.local_programs} regionLabel={regionLabel} />
                    )}
                  </div>
                );
              })}
            </div>
          </section>

          {/* Expected Changes */}
          {active.expected_changes && active.expected_changes.length > 0 && (
            <section className="rounded-2xl bg-mint border border-trust/25 p-4">
              <div className="flex items-center gap-1.5 text-xs font-extrabold text-trust mb-2">
                <Sparkles className="w-3.5 h-3.5" />
                <span>이 계획으로 기대할 수 있는 변화</span>
              </div>
              <ul className="space-y-1.5 text-xs text-ink/90 list-disc pl-4">
                {active.expected_changes.map((c, i) => (
                  <li key={i}>{c}</li>
                ))}
              </ul>
            </section>
          )}

          {hasPendingCosts(active.items) && <p className="text-xs text-muted">{PENDING_COST_NOTE}</p>}
          {/* Notice */}
          <div className="rounded-xl bg-canvas border border-line p-3 flex items-start gap-2 text-[11px] text-muted">
            <Info className="w-3.5 h-3.5 shrink-0 mt-0.5" />
            <span>비용과 개인예산 사용 가능 여부는 담당 복지관·지자체 최종 확인이 필요해요.</span>
          </div>
        </div>
      ) : null}
    </MobileShell>
  );
};
