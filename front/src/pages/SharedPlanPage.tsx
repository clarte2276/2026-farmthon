import React, { useEffect } from "react";
import { useQuery } from "@tanstack/react-query";
import { Home } from "lucide-react";
import { ApiError, formatWon } from "../api/client";
import { fetchSharedPlan } from "../api/planable";
import { MobileShell } from "../components/layout/MobileShell";
import { usePlanStore } from "../store/usePlanStore";

interface SharedPlanPageProps {
  shareCode: string;
  onGoHome: () => void;
}

export const SharedPlanPage: React.FC<SharedPlanPageProps> = ({ shareCode, onGoHome }) => {
  const { setTtsText } = usePlanStore();
  const query = useQuery({
    queryKey: ["shared-plan", shareCode],
    queryFn: () => fetchSharedPlan(shareCode),
    retry: (failures, err) => !(err instanceof ApiError && [404, 410].includes(err.status)) && failures < 1,
    staleTime: 0,
  });

  const snap = query.data?.snapshot;
  const plan = snap?.plan;
  const expired = query.error instanceof ApiError && query.error.status === 410;

  useEffect(() => {
    if (plan) {
      setTtsText(
        `공유된 플랜에이블 개인예산 모의 이용계획서입니다. ${plan.name}, 총 사용 예정 금액은 ${formatWon(plan.total_cost)}이에요.`,
      );
    }
  }, [plan, setTtsText]);

  return (
    <MobileShell
      hideProgress
      footer={
        <button
          type="button"
          onClick={onGoHome}
          className="touch-btn w-full rounded-xl bg-pri text-white font-extrabold text-sm inline-flex items-center justify-center gap-1.5"
        >
          <Home className="w-4 h-4" /> 나도 모의계획 세워 보기
        </button>
      }
    >
      {query.isLoading ? (
        <p className="text-sm text-muted text-center py-12">공유된 이용계획서를 불러오는 중이에요...</p>
      ) : query.isError || !plan ? (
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
          <div className="rounded-2xl border-2 border-pri/25 bg-white p-4">
            <div className="flex items-center justify-between mb-2">
              <span className="text-xs font-extrabold text-pri">공유된 모의 이용계획서</span>
              <span className="text-[11px] font-bold px-2 py-0.5 rounded-full bg-canvas border border-line text-muted">
                #{shareCode}
              </span>
            </div>
            <h1 className="text-lg font-black text-ink">{plan.name}</h1>
            <p className="text-xs text-muted mt-1">
              {snap.budget?.months || 6}개월 모의계획
            </p>

            <div className="mt-4 pt-3 border-t border-line space-y-2 text-xs">
              {(plan.items || [])
                .filter((it) => it.count > 0)
                .map((it, idx) => (
                  <div key={idx} className="flex justify-between">
                    <span className="font-bold text-ink">
                      {it.title} ({it.count}
                      {it.unit_label})
                    </span>
                    <span className="font-extrabold text-ink">{formatWon(it.unit_price * it.count)}</span>
                  </div>
                ))}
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
                      ((snap.budget?.target_budget ?? snap.budget?.total_limit ?? 0) - plan.total_cost),
                  )}
                </span>
              </div>
            </div>
            <p className="mt-3 text-[11px] text-muted text-center">※ 모의계획이며 실제 신청이 아닙니다.</p>
          </div>

        </div>
      )}
    </MobileShell>
  );
};
