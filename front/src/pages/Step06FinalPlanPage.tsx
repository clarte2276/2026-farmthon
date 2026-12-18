import React, { useEffect, useMemo, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  AlertTriangle,
  CheckCircle2,
  ClipboardList,
  Copy,
  FileText,
  Mail,
  Printer,
  RotateCcw,
  Share2,
  SlidersHorizontal,
  UserCheck,
} from "lucide-react";
import { formatWon } from "../api/client";
import { fetchDisabilities } from "../api/meta";
import { createCounselorShare, fetchExportText } from "../api/planable";
import { CounselorReport } from "../components/common/CounselorReport";
import { LoadingSteps } from "../components/common/LoadingSteps";
import { OntologyBadge } from "../components/common/OntologyBadge";
import { PlanExpenses } from "../components/common/PlanExpenses";
import { MobileShell } from "../components/layout/MobileShell";
import { StepHeader } from "../components/layout/StepHeader";
import { usePlanStore } from "../store/usePlanStore";

const VOUCHER_SHORT_NAMES: Record<string, string> = {
  activity: "활동지원",
  day: "주간활동",
  after: "방과후활동",
  rehab: "발달재활",
};

type ViewTab = "user" | "counselor";

export const Step06FinalPlanPage: React.FC = () => {
  const {
    session,
    activePlanIndex,
    counselorReport,
    counselorShareCode,
    setCounselorBundle,
    setStep,
    resetSession,
    setTtsText,
    showToast,
  } = usePlanStore();

  const [activeTab, setActiveTab] = useState<ViewTab>("user");
  const [fallbackCopyUrl, setFallbackCopyUrl] = useState<string | null>(null);
  const [loadingCounselor, setLoadingCounselor] = useState(false);
  const fetchStarted = useRef(false);
  const disabilitiesQuery = useQuery({ queryKey: ["meta-disabilities"], queryFn: fetchDisabilities });

  // Automatically hydrate counselor report if user reloaded Step 06 directly
  useEffect(() => {
    if (!session || session.status !== "confirmed" || counselorReport || fetchStarted.current) return;
    fetchStarted.current = true;
    setLoadingCounselor(true);
    createCounselorShare(session.session_id)
      .then(({ report, share_code }) => setCounselorBundle(report, share_code))
      .catch(() => {
        fetchStarted.current = false;
      })
      .finally(() => setLoadingCounselor(false));
  }, [session, counselorReport, setCounselorBundle]);

  useEffect(() => {
    return () => {
      delete document.documentElement.dataset.printMode;
    };
  }, []);

  const plan = session?.plans[activePlanIndex] || session?.plans[0];
  const prof = session?.profile;
  const budget = session?.budget || {};
  const onto = session?.ontology_context || {};
  const checklist = session?.policy_checklist || [];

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
    if (plan) {
      setTtsText(
        `6단계 최종 결정. 온토리 개인예산 모의 이용계획서가 완성되었어요. 총 사용 예정 금액은 ${formatWon(plan.total_cost)}이고 남은 예산은 ${formatWon(plan.remaining_budget)}이에요. 지원받기 전에 확인할 일도 읽어 주세요.`,
      );
    }
  }, [plan, setTtsText]);

  const userShareUrl = session?.share_code ? `${window.location.origin}/shared/${session.share_code}` : "";
  const counselorShareUrl = counselorShareCode ? `${window.location.origin}/shared/${counselorShareCode}` : "";
  const currentShareUrl = activeTab === "counselor" ? counselorShareUrl : userShareUrl;

  const handleCopyShare = async () => {
    if (!currentShareUrl) return;
    try {
      await navigator.clipboard.writeText(currentShareUrl);
      showToast(
        activeTab === "counselor"
          ? "상담사용 분석 보고서 링크를 복사했어요!"
          : "모의 이용계획서 링크를 복사했어요!",
      );
      setFallbackCopyUrl(null);
    } catch {
      setFallbackCopyUrl(currentShareUrl);
    }
  };

  const handleEmailShare = () => {
    if (!currentShareUrl) return;
    const subject = encodeURIComponent(
      activeTab === "counselor"
        ? "온토리 상담사용 이용계획 분석 보고서"
        : "온토리 개인예산 모의 이용계획서",
    );
    const body = encodeURIComponent(currentShareUrl);
    window.location.href = `mailto:?subject=${subject}&body=${body}`;
  };

  const triggerPrint = (mode: ViewTab) => {
    const prevTitle = document.title;
    document.documentElement.dataset.printMode = mode;
    document.title =
      mode === "counselor" ? "온토리_상담사용_분석보고서" : "온토리_모의이용계획서";
    const cleanup = () => {
      delete document.documentElement.dataset.printMode;
      document.title = prevTitle;
      window.removeEventListener("afterprint", cleanup);
    };
    window.addEventListener("afterprint", cleanup);
    window.requestAnimationFrame(() => {
      window.requestAnimationFrame(() => window.print());
    });
  };

  const handleExport = async () => {
    if (!session) return;
    try {
      const { text } = await fetchExportText(session.session_id);
      const url = URL.createObjectURL(new Blob([text], { type: "text/plain;charset=utf-8" }));
      const link = document.createElement("a");
      link.href = url;
      link.download = "온토리_모의이용계획서.txt";
      link.click();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    } catch {
      showToast("이용계획서를 저장하지 못했어요. 다시 시도해 주세요.");
    }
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
          {activeTab === "user" ? (
            <>
              <div className="grid grid-cols-2 gap-2">
                <button
                  type="button"
                  onClick={() => triggerPrint("user")}
                  className="touch-btn rounded-xl border border-acc/40 bg-peach text-xs font-extrabold text-pri inline-flex items-center justify-center gap-1"
                >
                  <Printer className="w-3.5 h-3.5" /> 사용자용 PDF
                </button>
                <button
                  type="button"
                  onClick={handleExport}
                  className="touch-btn rounded-xl border border-line bg-white text-xs font-extrabold text-ink inline-flex items-center justify-center gap-1"
                >
                  <FileText className="w-3.5 h-3.5 text-trust" /> 텍스트 저장
                </button>
              </div>
              <div className="grid grid-cols-2 gap-2">
                <button
                  type="button"
                  disabled={!userShareUrl}
                  onClick={handleEmailShare}
                  className="touch-btn rounded-xl border border-line bg-white text-xs font-extrabold text-ink inline-flex items-center justify-center gap-1 disabled:opacity-40"
                >
                  <Mail className="w-3.5 h-3.5 text-pri" /> 이메일 공유
                </button>
                <button
                  type="button"
                  disabled={!userShareUrl}
                  onClick={handleCopyShare}
                  className="touch-btn rounded-xl border border-line bg-white text-xs font-extrabold text-ink inline-flex items-center justify-center gap-1 disabled:opacity-40"
                >
                  <Share2 className="w-3.5 h-3.5 text-pri" /> 링크 복사
                </button>
              </div>
              <p className="text-[11px] text-muted">
                사용자용 공유 링크에는 계획 항목과 금액만 표시돼요.
              </p>
            </>
          ) : (
            <>
              <div className="grid grid-cols-3 gap-2">
                <button
                  type="button"
                  disabled={!counselorReport}
                  onClick={() => triggerPrint("counselor")}
                  className="touch-btn rounded-xl border border-trust/40 bg-mint text-xs font-extrabold text-trust inline-flex items-center justify-center gap-1 disabled:opacity-40"
                >
                  <Printer className="w-3.5 h-3.5" /> 상담사용 PDF
                </button>
                <button
                  type="button"
                  disabled={!counselorShareUrl}
                  onClick={handleEmailShare}
                  className="touch-btn rounded-xl border border-line bg-white text-xs font-extrabold text-ink inline-flex items-center justify-center gap-1 disabled:opacity-40"
                >
                  <Mail className="w-3.5 h-3.5 text-trust" /> 이메일
                </button>
                <button
                  type="button"
                  disabled={!counselorShareUrl}
                  onClick={handleCopyShare}
                  className="touch-btn rounded-xl border border-line bg-white text-xs font-extrabold text-ink inline-flex items-center justify-center gap-1 disabled:opacity-40"
                >
                  <Share2 className="w-3.5 h-3.5 text-trust" /> 링크 복사
                </button>
              </div>
              <p className="text-[11px] text-muted">
                상담사용 링크를 공유하면 상담원이 웹에서 인적사항·대화 분석·출처 자료를 바로 보고 PDF로 저장할 수 있어요.
              </p>
            </>
          )}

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
      <div className="no-print">
        <StepHeader
          stepCode="06"
          stepLabel="최종 결정"
          title="이용계획이 완성되었어요"
          subtitle="사용자용 계획서와 상담사용 분석 보고서를 웹에서 바로 보고 공유하거나 PDF로 저장할 수 있어요."
          onBack={() => setStep("5")}
        />

        {/* User / Counselor Web View Switcher */}
        <div className="grid grid-cols-2 gap-2 mb-4">
          <button
            type="button"
            aria-pressed={activeTab === "user"}
            onClick={() => {
              setActiveTab("user");
              setFallbackCopyUrl(null);
            }}
            className={`touch-btn rounded-xl border text-xs font-extrabold inline-flex items-center justify-center gap-1.5 transition ${
              activeTab === "user"
                ? "bg-pri text-white border-pri shadow-sm"
                : "bg-white text-ink border-line hover:bg-canvas"
            }`}
          >
            <UserCheck className="w-4 h-4 shrink-0" />
            <span>사용자용 계획서</span>
          </button>
          <button
            type="button"
            aria-pressed={activeTab === "counselor"}
            onClick={() => {
              setActiveTab("counselor");
              setFallbackCopyUrl(null);
            }}
            className={`touch-btn rounded-xl border text-xs font-extrabold inline-flex items-center justify-center gap-1.5 transition ${
              activeTab === "counselor"
                ? "bg-trust text-white border-trust shadow-sm"
                : "bg-white text-ink border-line hover:bg-canvas"
            }`}
          >
            <ClipboardList className="w-4 h-4 shrink-0" />
            <span>상담사용 보고서</span>
          </button>
        </div>
      </div>

      {/* User Plan Document (shown on user tab & User PDF print) */}
      <div className={`user-print-doc ${activeTab === "user" ? "block" : "hidden"}`}>
        <article className="rounded-2xl border-2 border-pri/25 bg-white p-4 shadow-sm mb-4">
          <div className="flex items-start justify-between gap-2 pb-3 border-b border-line">
            <div>
              <span className="text-[11px] font-extrabold text-pri">
                온토리 개인예산 모의 이용계획서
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
              <dt className="text-muted text-[11px]">계획 기간</dt>
              <dd className="font-bold text-ink">{budget.months || 6}개월</dd>
            </div>
            <div className="col-span-2">
              <dt className="text-muted text-[11px]">이용 바우처</dt>
              <dd className="font-bold text-ink">{voucherDisplay}</dd>
            </div>
          </dl>

          {/* Region status badges */}
          <div className="flex flex-wrap gap-1.5 py-2.5 border-b border-line">
            {onto.is_pilot_2026_r1 ? (
              <OntologyBadge label="2026 개인예산제 시범지역" />
            ) : (
              <OntologyBadge label="비시범지역 모의체험" />
            )}
            {onto.is_pilot_beneficiary_r8 && <OntologyBadge label="시범사업 상담을 받아 보세요" />}
            {Array.isArray(onto.coverage_gap_disabilities) &&
              onto.coverage_gap_disabilities.length > 0 && (
                <OntologyBadge label="건강보험 보조기기 지원 없음" />
              )}
            {session.share_code && (
              <span className="inline-flex items-center px-2 py-0.5 rounded-full text-[11px] font-bold bg-canvas border border-line text-muted">
                공유코드: {session.share_code}
              </span>
            )}
          </div>

          {/* Final items table */}
          <div className="py-3 border-b border-line">
            <PlanExpenses items={plan.items} />
          </div>

          {/* Totals */}
          <div className="pt-3 space-y-1.5 text-xs">
            <div className="flex justify-between">
              <span className="text-muted">총 사용 예정</span>
              <span className="text-base font-black text-pri">{formatWon(plan.total_cost)}</span>
            </div>
            <div className="flex justify-between">
              <span className="text-muted">희망 예산 (총 한도 {formatWon(budget.total_limit)})</span>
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

        {/* User Checklist */}
        {checklist.length > 0 && (
          <section className="mb-4">
            <h3 className="text-xs font-extrabold text-ink mb-2">
              지원받기 전에 확인할 일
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
                  <div key={idx} className={`print-keep rounded-2xl border p-3.5 text-xs ${cls}`}>
                    <div className="flex items-start gap-2">
                      {item.severity === "success" ? (
                        <CheckCircle2 className="w-4 h-4 shrink-0 mt-0.5" />
                      ) : (
                        <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
                      )}
                      <div>
                        <div className="font-extrabold">{item.title}</div>
                        {item.detail.includes("\n") ? (
                          <ul className="mt-1 list-disc space-y-1 pl-4 leading-relaxed text-ink/85">
                            {item.detail.split("\n").filter(Boolean).map((line, i) => <li key={i}>{line}</li>)}
                          </ul>
                        ) : <p className="mt-1 leading-relaxed text-ink/85">{item.detail}</p>}
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          </section>
        )}
      </div>

      {/* Counselor Report Document (shown on counselor tab & Counselor PDF print) */}
      <div className={`counselor-print-doc ${activeTab === "counselor" ? "block" : "hidden"}`}>
        {counselorReport ? (
          <div className="rounded-2xl border border-line bg-white p-4 shadow-sm print:border-0 print:p-0 print:shadow-none">
            <CounselorReport report={counselorReport} />
          </div>
        ) : loadingCounselor ? (
          <LoadingSteps
            variant="jump"
            title="상담사용 보고서를 정리하고 있어요"
            subtitle="대화 기록과 출처 자료를 한눈에 볼 수 있게 만들고 있어요."
            steps={[
              { step: 1, label: "이용자 인적사항·바우처 정리", status: "done" },
              { step: 2, label: "대화 기록 분석 및 출처 연결", status: "active" },
              { step: 3, label: "상담사용 공유 링크 생성", status: "pending" },
            ]}
          />
        ) : (
          <div className="my-6 rounded-2xl border border-line bg-canvas p-5 text-center">
            <p className="text-xs text-muted">상담사용 보고서를 아직 불러오지 못했어요.</p>
            <button
              type="button"
              onClick={() => {
                setLoadingCounselor(true);
                createCounselorShare(session.session_id)
                  .then(({ report, share_code }) => setCounselorBundle(report, share_code))
                  .catch(() => showToast("상담사용 보고서를 만들지 못했어요. 다시 시도해 주세요."))
                  .finally(() => setLoadingCounselor(false));
              }}
              className="touch-btn mt-3 px-4 rounded-xl bg-trust text-white text-xs font-extrabold"
            >
              상담사용 보고서 다시 만들기
            </button>
          </div>
        )}
      </div>

      {/* Fallback manual copy box if clipboard permission denied */}
      {fallbackCopyUrl && (
        <div className="no-print mt-4 rounded-2xl border border-acc bg-peach p-3">
          <div className="flex items-center justify-between text-xs font-bold text-pri mb-1.5">
            <span className="inline-flex items-center gap-1">
              <Copy className="w-3.5 h-3.5" /> 아래 링크를 길게 눌러 복사해 주세요
            </span>
          </div>
          <textarea
            readOnly
            rows={2}
            value={fallbackCopyUrl}
            className="w-full rounded-xl border border-line bg-white p-2 text-xs text-ink"
          />
        </div>
      )}
    </MobileShell>
  );
};
