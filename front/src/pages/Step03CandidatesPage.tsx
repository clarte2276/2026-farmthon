import React, { useEffect, useMemo, useRef, useState } from "react";
import { BookOpen, Check, RefreshCw, X } from "lucide-react";
import {
  getSession,
  streamRecommendCandidates,
  type AgentResponseSource,
  type CandidateItem,
  type PolicyCitation,
} from "../api/planable";
import { AgentReplySource } from "../components/common/AgentReplySource";
import { LoadingSteps, type ProgressStepItem } from "../components/common/LoadingSteps";
import { Ontori } from "../components/common/Ontori";
import { OntologyBadge } from "../components/common/OntologyBadge";
import { MobileShell } from "../components/layout/MobileShell";
import { StepHeader } from "../components/layout/StepHeader";
import { citationLabel, SOURCE_TYPE_META, unitCostLabel } from "../planPresentation";
import { usePlanStore } from "../store/usePlanStore";

const TABS: { id: "all" | CandidateItem["source_type"]; label: string }[] = [
  { id: "all", label: "전체" },
  { id: "activity", label: "활동·교육" },
  { id: "assistive_device", label: "보조기기" },
  { id: "welfare_service", label: "복지서비스" },
];

const RECOMMENDATION_STEPS: ProgressStepItem[] = [
  { step: 1, label: "이야기 내용 살펴보기", status: "pending" },
  { step: 2, label: "이야기에 맞는 활동과 지원 찾아보기", status: "pending" },
  { step: 3, label: "빠진 활동이나 도움 확인하기", status: "pending" },
];

export const Step03CandidatesPage: React.FC = () => {
  const {
    session,
    setSession,
    setStep,
    selectedCandidateIds,
    setSelectedCandidateIds,
    setTtsText,
    showToast,
  } = usePlanStore();

  const inFlight = useRef(false);
  const [loading, setLoading] = useState(false);
  const [source, setSource] = useState<AgentResponseSource>();
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [filter, setFilter] = useState<"all" | CandidateItem["source_type"]>("all");
  const [citationModal, setCitationModal] = useState<PolicyCitation | null>(null);
  const [progressSteps, setProgressSteps] = useState(RECOMMENDATION_STEPS);

  const candidates = session?.candidates || [];
  const reviewNotice = session?.ontology_context.candidate_review_notice;

  const runRecommend = async () => {
    if (!session || inFlight.current) return;
    inFlight.current = true;
    setLoading(true);
    setSource(undefined);
    setErrorMsg(null);
    setProgressSteps(RECOMMENDATION_STEPS);

    try {
      let received: CandidateItem[] = [];
      await streamRecommendCandidates(session.session_id, (event, data) => {
        if (event === "progress" && data?.step) {
          setProgressSteps((prev) =>
            prev.map((s) => (s.step === data.step ? { ...s, label: data.label || s.label, status: data.status } : s)),
          );
        } else if (event === "result" && Array.isArray(data?.candidates)) {
          received = data.candidates;
          setSource(data.response_source);
        }
      });

      const refreshed = await getSession(session.session_id);
      setSession(refreshed);
      const list = refreshed.candidates.length > 0 ? refreshed.candidates : received;
      if (usePlanStore.getState().selectedCandidateIds.length === 0) {
        setSelectedCandidateIds(list.slice(0, 3).map((c) => c.id));
      }
    } catch (err: any) {
      setErrorMsg(err?.message || "후보를 불러오는 중 문제가 생겼어요.");
      showToast(err?.message || "후보 조회 실패");
    } finally {
      inFlight.current = false;
      setLoading(false);
    }
  };

  useEffect(() => {
    if (session && candidates.length === 0 && !loading && !errorMsg) {
      runRecommend();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [session?.session_id]);

  useEffect(() => {
    setTtsText(
      `3단계 활동과 지원 후보 선택. 하고 싶은 활동과 보조기기를 골라 주세요. 현재 ${selectedCandidateIds.length}개 선택했어요.`,
    );
  }, [selectedCandidateIds.length, setTtsText]);

  const visibleCandidates = useMemo(() => {
    if (filter === "all") return candidates;
    return candidates.filter((c) => c.source_type === filter);
  }, [candidates, filter]);

  const toggleSelect = (id: string) => {
    if (selectedCandidateIds.includes(id)) {
      setSelectedCandidateIds(selectedCandidateIds.filter((x) => x !== id));
    } else {
      setSelectedCandidateIds([...selectedCandidateIds, id]);
    }
  };

  return (
    <MobileShell
      stepNum={3}
      footer={
        !loading && (
          <div className="flex gap-2">
            <button
              type="button"
              onClick={() => setStep("2")}
              className="touch-btn px-4 rounded-xl border border-line bg-white text-sm font-bold text-ink"
            >
              이전
            </button>
            <button
              type="button"
              disabled={selectedCandidateIds.length === 0}
              onClick={() => setStep("4")}
              className="touch-btn flex-1 rounded-xl bg-pri text-white font-extrabold text-sm shadow-sm disabled:opacity-40"
            >
              조합 만들기 ({selectedCandidateIds.length}개 선택) →
            </button>
          </div>
        )
      }
    >
      <StepHeader
        stepCode="03"
        stepLabel="활동·지원 후보 선택"
        title="하고 싶은 활동을 골라 주세요"
        subtitle="하고 싶은 활동과 필요한 도움을 골라 보세요."
        onBack={loading ? undefined : () => setStep("2")}
      />

      {loading ? (
        <LoadingSteps
          title="맞춤 후보를 찾고 있어요"
          subtitle="말씀하신 내용에 맞는 활동과 도움을 살펴보고 있어요."
          steps={progressSteps}
        />
      ) : errorMsg ? (
        <div className="my-8 rounded-2xl border border-danger/30 bg-dangerBg p-5 text-center">
          <p className="text-sm font-bold text-danger">{errorMsg}</p>
          <button
            type="button"
            onClick={runRecommend}
            className="touch-btn mt-4 px-5 rounded-xl bg-pri text-white text-xs font-extrabold inline-flex items-center gap-1.5"
          >
            <RefreshCw className="w-3.5 h-3.5" /> 다시 시도하기
          </button>
        </div>
      ) : (
        <>
          <div className="no-print mb-2 flex items-center gap-2">
            <Ontori pose="idea" className="h-12 w-10 shrink-0" />
            <AgentReplySource source={source} />
          </div>
          {typeof reviewNotice === "string" && reviewNotice && (
            <p className="mb-3 rounded-xl border border-acc/25 bg-peach/60 p-3 text-xs">{reviewNotice}</p>
          )}
          {/* Filter tabs & refresh */}
          <div className="flex items-center justify-between gap-2 mb-3">
            <div className="flex gap-1.5 overflow-x-auto no-scrollbar">
              {TABS.map((t) => (
                <button
                  key={t.id}
                  type="button"
                  onClick={() => setFilter(t.id)}
                  className={`shrink-0 px-3 py-1.5 rounded-full text-xs font-bold border transition ${
                    filter === t.id
                      ? "bg-ink text-white border-ink"
                      : "bg-white text-ink border-line hover:bg-canvas"
                  }`}
                >
                  {t.label}
                </button>
              ))}
            </div>
            <button
              type="button"
              onClick={runRecommend}
              title="후보 다시 추천받기"
              className="shrink-0 p-2 rounded-full border border-line text-muted hover:text-pri"
            >
              <RefreshCw className="w-3.5 h-3.5" />
            </button>
          </div>

          <div className="space-y-3">
            {visibleCandidates.map((c) => {
              const sel = selectedCandidateIds.includes(c.id);
              return (
                <div
                  key={c.id}
                  role="checkbox"
                  aria-checked={sel}
                  tabIndex={0}
                  onClick={() => toggleSelect(c.id)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter" || e.key === " ") {
                      e.preventDefault();
                      toggleSelect(c.id);
                    }
                  }}
                  className={`rounded-2xl border p-4 cursor-pointer transition ${
                    sel ? "bg-peach/70 border-acc shadow-sm" : "bg-white border-line hover:bg-canvas"
                  }`}
                >
                  <div className="flex items-start justify-between gap-2">
                    <div className="flex items-start gap-2.5">
                      <span
                        className={`mt-0.5 w-5 h-5 rounded-md border grid place-items-center shrink-0 ${
                          sel ? "bg-pri border-pri text-white" : "bg-white border-muted/50"
                        }`}
                      >
                        {sel && <Check className="w-3.5 h-3.5" />}
                      </span>
                      <div>
                        <div className="flex flex-wrap items-center gap-1.5">
                          <span
                            className={`inline-flex items-center px-2 py-0.5 rounded-md text-[10px] font-extrabold border ${SOURCE_TYPE_META[c.source_type].badgeClass}`}
                          >
                            {SOURCE_TYPE_META[c.source_type].label}
                          </span>
                          <h3 className="text-sm font-extrabold text-ink leading-snug">{c.title}</h3>
                        </div>
                        <p className="text-xs text-muted mt-1 leading-relaxed">{c.description}</p>
                      </div>
                    </div>
                  </div>

                  {/* Ontology Badges */}
                  <div className="flex flex-wrap gap-1.5 mt-2.5 pl-7">
                    {c.ontology_badges.map((b, i) => (
                      <OntologyBadge key={i} label={b} />
                    ))}
                  </div>

                  {/* Price + Policy Citation chip */}
                  <div className="flex items-center justify-between gap-2 mt-3 pt-2.5 border-t border-black/10 pl-7 text-xs">
                    <span className="font-extrabold text-pri">
                      {unitCostLabel(c)}
                    </span>

                    {c.policy_citation && (
                      <button
                        type="button"
                        onClick={(e) => {
                          e.stopPropagation();
                          setCitationModal(c.policy_citation || null);
                        }}
                        className="inline-flex items-center gap-1 text-[11px] font-bold text-trust underline underline-offset-2"
                      >
                        <BookOpen className="w-3 h-3" /> 정책 근거 보기
                      </button>
                    )}
                  </div>
                </div>
              );
            })}
          </div>
        </>
      )}

      {/* Policy Citation Bottom Sheet */}
      {citationModal && (
        <div
          className="fixed inset-0 z-50 bg-black/45 flex items-end justify-center"
          onClick={() => setCitationModal(null)}
        >
          <div
            role="dialog"
            aria-modal="true"
            aria-label="참고한 사업 안내"
            className="w-full max-w-[440px] bg-white rounded-t-2xl p-5 safe-bottom shadow-2xl"
            onClick={(e) => e.stopPropagation()}
          >
            <div className="flex items-center justify-between mb-2">
              <span className="text-xs font-extrabold text-trust bg-mint px-2.5 py-1 rounded-full">
                참고한 사업 안내
              </span>
              <button
                type="button"
                aria-label="닫기"
                onClick={() => setCitationModal(null)}
                className="p-2 text-muted hover:text-ink"
              >
                <X className="w-4 h-4" />
              </button>
            </div>
            <h3 className="text-sm font-extrabold text-ink">
              {citationLabel(citationModal)}
            </h3>
            <p className="text-xs text-ink/80 bg-canvas border border-line rounded-xl p-3 mt-2.5 leading-relaxed">
              {citationModal.summary}
            </p>
          </div>
        </div>
      )}
    </MobileShell>
  );
};
