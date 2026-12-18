import React, { useEffect } from "react";
import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, BookOpen, CheckCircle2, Home } from "lucide-react";
import { ApiError, formatWon } from "../api/client";
import { fetchSharedPlan } from "../api/planable";
import { OntologyBadge } from "../components/common/OntologyBadge";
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
  const checklist = query.data?.policy_checklist || [];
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
              {snap.profile?.sido} {snap.profile?.sigungu} · {snap.budget?.months || 6}개월 모의계획
            </p>

            <div className="flex flex-wrap gap-1.5 mt-3">
              {snap.ontology_context?.is_pilot_2026_r1 && (
                <OntologyBadge label="R1 2026 시범지역" />
              )}
              {snap.ontology_context?.is_pilot_beneficiary_r8 && (
                <OntologyBadge label="R8 시범수급자" />
              )}
            </div>

            <div className="mt-4 pt-3 border-t border-line space-y-2 text-xs">
              {(plan.items || [])
                .filter((it: any) => it.count > 0)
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

          {checklist.length > 0 && (
            <section className="space-y-2">
              <h2 className="text-xs font-extrabold text-ink">온톨로지 규정 체크리스트</h2>
              {checklist.map((item, i) => (
                <div key={i} className="rounded-xl border border-line bg-canvas p-3 text-xs">
                  <div className="flex items-start gap-2">
                    {item.severity === "success" ? (
                      <CheckCircle2 className="w-4 h-4 text-trust shrink-0 mt-0.5" />
                    ) : (
                      <AlertTriangle className="w-4 h-4 text-pri shrink-0 mt-0.5" />
                    )}
                    <div>
                      <div className="font-extrabold text-ink">{item.title}</div>
                      <p className="text-muted mt-0.5">{item.detail}</p>
                    </div>
                  </div>
                </div>
              ))}
            </section>
          )}

          {Array.isArray(snap.policy_citations) && snap.policy_citations.length > 0 && (
            <section className="rounded-2xl border border-line bg-canvas p-4">
              <div className="flex items-center gap-1.5 text-xs font-extrabold text-trust mb-2">
                <BookOpen className="w-4 h-4" />
                <span>참고 정책·지침 원문 출처 ({snap.policy_citations.length}건)</span>
              </div>
              <ul className="space-y-2 text-[11px] text-ink/85">
                {snap.policy_citations.slice(0, 4).map((c, i) => (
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
        </div>
      )}
    </MobileShell>
  );
};
