import React, { useEffect, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ClipboardList, Home, Printer, UserCheck } from "lucide-react";
import { ApiError, formatWon } from "../api/client";
import { fetchSharedPlan } from "../api/planable";
import { CounselorReport } from "../components/common/CounselorReport";
import { PlanExpenses } from "../components/common/PlanExpenses";
import { MobileShell } from "../components/layout/MobileShell";
import { usePlanStore } from "../store/usePlanStore";

interface SharedPlanPageProps {
  shareCode: string;
  onGoHome: () => void;
}

export const SharedPlanPage: React.FC<SharedPlanPageProps> = ({ shareCode, onGoHome }) => {
  const { setTtsText } = usePlanStore();
  const [activeTab, setActiveTab] = useState<"user" | "counselor">("user");

  const query = useQuery({
    queryKey: ["shared-plan", shareCode],
    queryFn: () => fetchSharedPlan(shareCode),
    retry: (failures, err) => !(err instanceof ApiError && [404, 410].includes(err.status)) && failures < 1,
    staleTime: 0,
  });

  const counselorReport = query.data?.counselor_report;
  const snap = query.data?.snapshot;
  const plan = snap?.plan;
  const hasBoth = Boolean(counselorReport && plan);
  const onlyCounselor = Boolean(counselorReport && !plan);
  const hasContent = Boolean(counselorReport || plan);
  const expired = query.error instanceof ApiError && query.error.status === 410;

  useEffect(() => {
    if (onlyCounselor) {
      setActiveTab("counselor");
    }
  }, [onlyCounselor]);

  useEffect(() => {
    return () => {
      delete document.documentElement.dataset.printMode;
    };
  }, []);

  useEffect(() => {
    if (activeTab === "counselor" && counselorReport) {
      setTtsText(
        `공유된 온토리 상담사용 이용계획 분석 보고서입니다. ${counselorReport.chat_analysis.summary}`,
      );
    } else if (plan) {
      setTtsText(
        `공유된 온토리 개인예산 모의 이용계획서입니다. ${plan.name}, 총 사용 예정 금액은 ${formatWon(plan.total_cost)}이에요.`,
      );
    }
  }, [activeTab, counselorReport, plan, setTtsText]);

  const handlePrint = () => {
    const mode = activeTab === "counselor" && counselorReport ? "counselor" : "user";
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

  return (
    <MobileShell
      hideProgress
      onBrandClick={onGoHome}
      footer={
        <div className="flex gap-2">
          <button
            type="button"
            onClick={onGoHome}
            className="touch-btn flex-1 rounded-xl bg-pri text-white font-extrabold text-sm inline-flex items-center justify-center gap-1.5"
          >
            <Home className="h-4 w-4 shrink-0" /> 나도 모의계획 세워 보기
          </button>
          {hasContent && (
            <button
              type="button"
              onClick={handlePrint}
              className="touch-btn flex items-center gap-1.5 rounded-xl border border-line px-3 text-xs font-bold"
            >
              <Printer className="h-4 w-4" />
              {hasBoth ? (activeTab === "counselor" ? "상담사용 PDF" : "사용자용 PDF") : "인쇄/PDF"}
            </button>
          )}
        </div>
      }
    >
      {query.isLoading ? (
        <p className="text-sm text-muted text-center py-12">공유된 문서를 불러오는 중이에요...</p>
      ) : query.isError || !hasContent ? (
        <div className="my-10 rounded-2xl border border-danger/30 bg-dangerBg p-5 text-center">
          <p className="text-sm font-bold text-danger">
            {expired ? "공유 기간이 만료되었어요." : "공유된 이용계획서를 불러올 수 없어요."}
          </p>
          <p className="text-xs text-muted mt-1">
            {expired ? "작성자에게 새 공유 링크를 요청해 주세요." : `공유 코드(${shareCode})와 연결 상태를 확인해 주세요.`}
          </p>
        </div>
      ) : (
        <div className="space-y-4">
          {hasBoth && (
            <div className="no-print grid grid-cols-2 gap-2">
              <button
                type="button"
                aria-pressed={activeTab === "user"}
                onClick={() => setActiveTab("user")}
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
                onClick={() => setActiveTab("counselor")}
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
          )}

          {plan && (
            <div className={`user-print-doc ${activeTab === "user" || !counselorReport ? "block" : "hidden"}`}>
              <div className="rounded-2xl border-2 border-pri/25 bg-white p-4">
                <div className="flex items-center justify-between mb-2">
                  <span className="text-xs font-extrabold text-pri">공유된 모의 이용계획서</span>
                  <span className="text-[11px] font-bold px-2 py-0.5 rounded-full bg-canvas border border-line text-muted">
                    #{shareCode}
                  </span>
                </div>
                <h1 className="text-lg font-black text-ink">{plan.name}</h1>
                <p className="text-xs text-muted mt-1">
                  {snap?.budget?.months || 6}개월 모의계획
                </p>

                <div className="mt-4 border-t border-line pt-3">
                  <PlanExpenses items={plan.items} />
                </div>

                <div className="mt-3 pt-3 border-t border-line space-y-1 text-xs">
                  <div className="flex justify-between items-baseline">
                    <span className="text-muted">총 사용 예정</span>
                    <span className="text-base font-black text-pri">{formatWon(plan.total_cost)}</span>
                  </div>
                  <div className="flex justify-between items-baseline">
                    <span className="text-muted">남은 예산</span>
                    <span className="font-extrabold text-trust">
                      {formatWon(
                        plan.remaining_budget ??
                          ((snap?.budget?.target_budget ?? snap?.budget?.total_limit ?? 0) - plan.total_cost),
                      )}
                    </span>
                  </div>
                </div>
                <p className="mt-3 text-[11px] text-muted text-center">※ 모의계획이며 실제 신청이 아닙니다.</p>
              </div>
            </div>
          )}

          {counselorReport && (
            <div className={`counselor-print-doc ${activeTab === "counselor" || !plan ? "block" : "hidden"}`}>
              <div className="rounded-2xl border border-line bg-white p-4 shadow-sm print:border-0 print:p-0 print:shadow-none">
                <CounselorReport report={counselorReport} />
              </div>
            </div>
          )}
        </div>
      )}
    </MobileShell>
  );
};
