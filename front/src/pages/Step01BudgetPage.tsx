import React, { useEffect, useMemo, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, Check } from "lucide-react";
import { formatWon } from "../api/client";
import { fetchVouchersMeta } from "../api/meta";
import { saveBudget, type SessionState } from "../api/planable";
import { MobileShell } from "../components/layout/MobileShell";
import { StepHeader } from "../components/layout/StepHeader";
import { usePlanStore } from "../store/usePlanStore";

interface VoucherDraft {
  id: "activity" | "day" | "after" | "rehab";
  selected: boolean;
  option: string;
  mode: "ref" | "manual";
  manual_amount: string;
}

const EMPTY_ELIGIBILITY: NonNullable<SessionState["budget"]["eligibility"]> = {};

const DEFAULT_VOUCHERS: VoucherDraft[] = [
  { id: "activity", selected: true, option: "10", mode: "ref", manual_amount: "" },
  { id: "day", selected: false, option: "기본형", mode: "ref", manual_amount: "" },
  { id: "after", selected: false, option: "방과후", mode: "ref", manual_amount: "" },
  { id: "rehab", selected: false, option: "다형", mode: "ref", manual_amount: "" },
];

export const Step01BudgetPage: React.FC = () => {
  const { session, setSession, setStep, setTtsText, showToast } = usePlanStore();
  const vMeta = useQuery({ queryKey: ["meta-vouchers"], queryFn: fetchVouchersMeta });

  const eligibility = session?.budget?.eligibility ?? EMPTY_ELIGIBILITY;

  const [vouchers, setVouchers] = useState<VoucherDraft[]>(() => {
    const saved = session?.budget?.vouchers || [];
    if (session?.budget?.total_limit == null) {
      return DEFAULT_VOUCHERS.map((d) => ({
        ...d,
        selected: d.selected && (eligibility[d.id]?.eligible ?? true),
      }));
    }
    const byId = new Map(saved.map((v) => [v.id, v]));
    return DEFAULT_VOUCHERS.map((d) => {
      const s = byId.get(d.id);
      const isElig = eligibility[d.id]?.eligible ?? true;
      if (!s) return { ...d, selected: false };
      return {
        id: d.id,
        selected: Boolean(s.selected) && isElig,
        option: s.option || d.option,
        mode: s.mode === "manual" ? "manual" : "ref",
        manual_amount: s.manual_amount ? String(s.manual_amount) : "",
      };
    });
  });

  const [months, setMonths] = useState<number>(session?.budget?.months || 6);
  const [ratio, setRatio] = useState<number>(session?.budget?.conversion_ratio || 20);
  const [targetPct, setTargetPct] = useState<number>(() => {
    if (session?.budget?.target_pct) return session.budget.target_pct;
    const lim = session?.budget?.total_limit || 0;
    const tgt = session?.budget?.target_budget || 0;
    if (lim > 0 && tgt > 0) return Math.min(100, Math.max(10, Math.round((tgt / lim) * 100)));
    return 80;
  });
  const [saving, setSaving] = useState(false);

  // Auto-deselect any voucher that became ineligible after profile changes
  useEffect(() => {
    setVouchers((prev) =>
      prev.map((v) =>
        eligibility[v.id] && !eligibility[v.id].eligible && v.selected
          ? { ...v, selected: false }
          : v,
      ),
    );
  }, [eligibility]);

  const updateVoucher = (id: VoucherDraft["id"], patch: Partial<VoucherDraft>) => {
    if (patch.manual_amount !== undefined && !/^\d{0,9}$/.test(patch.manual_amount)) return;
    setVouchers((prev) => prev.map((v) => (v.id === id ? { ...v, ...patch } : v)));
  };

  const monthlyVoucherTotal = useMemo(() => {
    const meta = vMeta.data;
    if (!meta) return 0;
    let sum = 0;
    for (const v of vouchers) {
      if (!v.selected) continue;
      if (eligibility[v.id] && !eligibility[v.id].eligible) continue;
      if (v.mode === "manual" || v.option === "manual") {
        sum += Number(v.manual_amount.replace(/[^0-9]/g, "")) || 0;
      } else if (v.id === "activity") {
        const tier = meta.activity_tiers[Number(v.option)];
        if (tier) sum += tier.monthly_krw;
      } else if (v.id === "day") {
        const d = meta.day_activity_options.find((x) => x.id === v.option);
        if (d) sum += d.ref_monthly_krw;
      } else if (v.id === "after") {
        sum += meta.after_school_option.ref_monthly_krw;
      } else if (v.id === "rehab") {
        const r = meta.rehab_options.find((x) => x.id === v.option);
        if (r) sum += r.monthly_krw;
      }
    }
    return sum;
  }, [vouchers, vMeta.data, eligibility]);

  const monthlyLimit = Math.floor(monthlyVoucherTotal * ratio / 100);
  const totalLimit = monthlyLimit * months;
  const targetBudget = Math.floor(totalLimit * targetPct / 100);

  const actSelected = vouchers.find((v) => v.id === "activity")?.selected;
  const dayV = vouchers.find((v) => v.id === "day");
  const showDayDeductionWarn = Boolean(actSelected && dayV?.selected && dayV.option === "확장형");
  const actV = vouchers.find((v) => v.id === "activity");
  const showAct15Warn = Boolean(actV?.selected && actV.option === "14");

  useEffect(() => {
    setTtsText(
      `1단계 예산과 목표. 이용 중인 바우처를 고르고 개인예산 전환 비율과 계획 기간을 정해요. 현재 한 달 전환액은 ${formatWon(monthlyLimit)}, ${months}개월 총 한도는 ${formatWon(totalLimit)}이에요.`,
    );
  }, [monthlyLimit, months, totalLimit, setTtsText]);

  const handleSave = async () => {
    if (!session) return;
    if (monthlyVoucherTotal <= 0) {
      showToast("최소 1개 이상의 바우처를 선택하거나 금액을 입력해 주세요.");
      return;
    }
    setSaving(true);
    try {
      const payload = {
        vouchers: vouchers
          .filter((v) => v.selected)
          .map((v) => ({
            id: v.id,
            selected: true,
            option: v.option,
            mode: v.mode,
            manual_amount: v.manual_amount ? Number(v.manual_amount.replace(/[^0-9]/g, "")) : null,
          })),
        conversion_ratio: ratio,
        months,
        target_pct: targetPct,
      };
      const updated = await saveBudget(session.session_id, payload);
      setSession(updated);
      setStep("2");
    } catch (err: any) {
      showToast(err?.message || "예산 저장 중 오류가 생겼어요.");
    } finally {
      setSaving(false);
    }
  };

  const voucherLabels: Record<VoucherDraft["id"], { title: string; sub: string }> = {
    activity: { title: "장애인 활동지원서비스", sub: "1~15구간 또는 통지서 금액 직접 입력" },
    day: { title: "발달장애인 주간활동서비스", sub: "기본형(132시간) / 확장형(176시간)" },
    after: { title: "청소년 발달장애인 방과후활동", sub: "월 66시간 기준" },
    rehab: { title: "발달재활서비스", sub: "다/가/나/라/마 소득유형별 지원금" },
  };

  return (
    <MobileShell
      stepNum={1}
      footer={
        <div className="flex gap-2">
          <button
            type="button"
            onClick={() => setStep("1a")}
            className="touch-btn px-4 rounded-xl border border-line bg-white text-sm font-bold text-ink"
          >
            이전
          </button>
          <button
            type="button"
            disabled={saving}
            onClick={handleSave}
            className="touch-btn flex-1 rounded-xl bg-pri text-white font-extrabold text-sm shadow-sm disabled:opacity-50"
          >
            {saving ? "한도 검증 중..." : "비전 이야기 나누기 →"}
          </button>
        </div>
      }
    >
      <StepHeader
        stepCode="01"
        stepLabel="예산과 목표"
        title="예산과 목표를 정해요"
        subtitle="이용 중인 4대 바우처 급여의 최대 20%를 개인예산으로 전환해 모의계획을 세워요."
        onBack={() => setStep("1a")}
      />

      {/* 4 Vouchers */}
      <section className="space-y-2.5 mb-5">
        <div className="text-xs font-extrabold text-ink">이용 중인 바우처 선택</div>
        {vouchers.map((v) => {
          const elig = eligibility[v.id];
          const isElig = elig ? elig.eligible : true;
          const info = voucherLabels[v.id];

          return (
            <div
              key={v.id}
              className={`rounded-2xl border p-3.5 transition ${
                v.selected
                  ? "bg-peach/60 border-acc"
                  : isElig
                    ? "bg-white border-line"
                    : "bg-canvas border-line opacity-75"
              }`}
            >
              <button
                type="button"
                disabled={!isElig}
                onClick={() => isElig && updateVoucher(v.id, { selected: !v.selected })}
                className="w-full flex items-start gap-2.5 text-left disabled:cursor-not-allowed"
              >
                <span
                  className={`mt-0.5 w-5 h-5 rounded-md border grid place-items-center shrink-0 ${
                    v.selected ? "bg-pri border-pri text-white" : "bg-white border-muted/50"
                  }`}
                >
                  {v.selected && <Check className="w-3.5 h-3.5" />}
                </span>
                <div className="flex-1">
                  <div className="flex items-center justify-between gap-2">
                    <span className="text-sm font-extrabold text-ink">{info.title}</span>
                    {!isElig && (
                      <span className="text-[10px] font-bold px-2 py-0.5 rounded-full bg-white border border-line text-muted shrink-0">
                        자격 미충족
                      </span>
                    )}
                  </div>
                  <p className="text-[11px] text-muted mt-0.5">
                    {isElig ? info.sub : elig?.reason || info.sub}
                  </p>
                </div>
              </button>

              {v.selected && isElig && (
                <div className="mt-3 pt-3 border-t border-acc/20 space-y-2">
                  {v.id === "activity" && (
                    <>
                      <select
                        aria-label="활동지원 구간 선택"
                        value={v.mode === "manual" ? "manual" : v.option}
                        onChange={(e) => {
                          if (e.target.value === "manual") {
                            updateVoucher("activity", { mode: "manual", option: "manual" });
                          } else {
                            updateVoucher("activity", { mode: "ref", option: e.target.value });
                          }
                        }}
                        className="touch-btn w-full px-3 py-2 rounded-xl border border-line bg-white text-xs font-bold text-ink"
                      >
                        {(vMeta.data?.activity_tiers || []).map((t) => (
                          <option key={t.index} value={String(t.index)}>
                            {t.tier} · 월 {t.monthly_krw.toLocaleString()}원 ({t.score_range})
                          </option>
                        ))}
                        <option value="manual">통지서 금액 직접 입력</option>
                      </select>
                      {v.mode === "manual" && (
                        <input
                          type="number"
                          inputMode="numeric"
                          value={v.manual_amount}
                          onChange={(e) => updateVoucher("activity", { manual_amount: e.target.value })}
                          placeholder="월 바우처 금액(원) 입력"
                          className="touch-btn w-full px-3 py-2 rounded-xl border border-line bg-white text-xs font-bold"
                        />
                      )}
                    </>
                  )}

                  {v.id === "day" && (
                    <>
                      <div className="grid grid-cols-2 gap-2">
                        {(vMeta.data?.day_activity_options || []).map((opt) => (
                          <button
                            key={opt.id}
                            type="button"
                            onClick={() => updateVoucher("day", { option: opt.id })}
                            className={`touch-btn px-2 py-2 rounded-xl border text-xs font-bold ${
                              v.option === opt.id
                                ? "bg-white border-pri text-pri"
                                : "bg-white/70 border-line text-ink"
                            }`}
                          >
                            <div>{opt.label}</div>
                            <div className="text-[10px] text-muted">{formatWon(opt.ref_monthly_krw)}</div>
                          </button>
                        ))}
                      </div>
                      <div className="grid grid-cols-2 gap-1.5">
                        <button
                          type="button"
                          onClick={() => updateVoucher("day", { mode: "ref" })}
                          className={`py-1.5 rounded-lg border text-[11px] font-bold ${
                            v.mode === "ref" ? "bg-white border-pri text-pri" : "bg-white/60 border-line text-muted"
                          }`}
                        >
                          참고 계산값 사용
                        </button>
                        <button
                          type="button"
                          onClick={() => updateVoucher("day", { mode: "manual" })}
                          className={`py-1.5 rounded-lg border text-[11px] font-bold ${
                            v.mode === "manual" ? "bg-white border-pri text-pri" : "bg-white/60 border-line text-muted"
                          }`}
                        >
                          금액 직접 입력
                        </button>
                      </div>
                      {v.mode === "manual" && (
                        <input
                          type="number"
                          inputMode="numeric"
                          value={v.manual_amount}
                          onChange={(e) => updateVoucher("day", { manual_amount: e.target.value })}
                          placeholder="통지서 월 금액(원) 입력"
                          className="touch-btn w-full px-3 py-2 rounded-xl border border-line bg-white text-xs font-bold"
                        />
                      )}
                    </>
                  )}

                  {v.id === "after" && (
                    <>
                      <div className="text-xs font-bold text-pri bg-white px-3 py-2 rounded-xl border border-line">
                        월 66시간 참고 금액: {formatWon(vMeta.data?.after_school_option.ref_monthly_krw || 1139820)}
                      </div>
                      <div className="grid grid-cols-2 gap-1.5">
                        <button
                          type="button"
                          onClick={() => updateVoucher("after", { mode: "ref" })}
                          className={`py-1.5 rounded-lg border text-[11px] font-bold ${
                            v.mode === "ref" ? "bg-white border-pri text-pri" : "bg-white/60 border-line text-muted"
                          }`}
                        >
                          참고 계산값 사용
                        </button>
                        <button
                          type="button"
                          onClick={() => updateVoucher("after", { mode: "manual" })}
                          className={`py-1.5 rounded-lg border text-[11px] font-bold ${
                            v.mode === "manual" ? "bg-white border-pri text-pri" : "bg-white/60 border-line text-muted"
                          }`}
                        >
                          금액 직접 입력
                        </button>
                      </div>
                      {v.mode === "manual" && (
                        <input
                          type="number"
                          inputMode="numeric"
                          value={v.manual_amount}
                          onChange={(e) => updateVoucher("after", { manual_amount: e.target.value })}
                          placeholder="통지서 월 금액(원) 입력"
                          className="touch-btn w-full px-3 py-2 rounded-xl border border-line bg-white text-xs font-bold"
                        />
                      )}
                    </>
                  )}

                  {v.id === "rehab" && (
                    <>
                      <select
                        aria-label="발달재활 소득유형 선택"
                        value={v.mode === "manual" ? "manual" : v.option}
                        onChange={(e) => {
                          if (e.target.value === "manual") {
                            updateVoucher("rehab", { mode: "manual", option: "manual" });
                          } else {
                            updateVoucher("rehab", { option: e.target.value, mode: "ref" });
                          }
                        }}
                        className="touch-btn w-full px-3 py-2 rounded-xl border border-line bg-white text-xs font-bold text-ink"
                      >
                        {(vMeta.data?.rehab_options || []).map((r) => (
                          <option key={r.id} value={r.id}>
                            {r.label} · 월 {r.monthly_krw.toLocaleString()}원
                          </option>
                        ))}
                        <option value="manual">통지서 금액 직접 입력</option>
                      </select>
                      {v.mode === "manual" && (
                        <input
                          type="number"
                          inputMode="numeric"
                          value={v.manual_amount}
                          onChange={(e) => updateVoucher("rehab", { manual_amount: e.target.value })}
                          placeholder="월 바우처 금액(원) 입력"
                          className="touch-btn w-full px-3 py-2 rounded-xl border border-line bg-white text-xs font-bold"
                        />
                      )}
                    </>
                  )}
                </div>
              )}
            </div>
          );
        })}
      </section>

      {/* Official domain warnings */}
      {showDayDeductionWarn && (
        <div className="mb-3 rounded-2xl p-3 bg-amber-50 border border-amber-300 flex items-start gap-2 text-xs">
          <AlertTriangle className="w-4 h-4 text-amber-700 shrink-0 mt-0.5" />
          <p className="text-amber-900">
            <strong>활동지원 22시간 차감 안내:</strong> 주간활동 확장형과 활동지원서비스를 함께 이용하면
            활동지원 월 22시간이 차감돼요.
          </p>
        </div>
      )}
      {showAct15Warn && (
        <div className="mb-3 rounded-2xl p-3 bg-canvas border border-line flex items-start gap-2 text-xs">
          <AlertTriangle className="w-4 h-4 text-pri shrink-0 mt-0.5" />
          <p className="text-ink/80">
            <strong>15구간 출처 차이 안내:</strong> 공식 출처에 따라 1,040,000원 / 1,004,000원 차이가 있어
            통지서 금액을 확인해 주세요.
          </p>
        </div>
      )}

      {/* Period & Conversion Ratio */}
      <section className="grid grid-cols-2 gap-3 mb-5">
        <div>
          <label className="block text-xs font-extrabold text-ink mb-2">계획 기간</label>
          <div className="grid grid-cols-3 gap-1.5">
            {[3, 6, 12].map((m) => (
              <button
                key={m}
                type="button"
                onClick={() => setMonths(m)}
                className={`touch-btn rounded-xl border text-xs font-extrabold ${
                  months === m ? "bg-peach border-acc text-pri" : "bg-white border-line text-ink"
                }`}
              >
                {m}개월
              </button>
            ))}
          </div>
        </div>

        <div>
          <label className="block text-xs font-extrabold text-ink mb-2">
            전환 비율 ({ratio}%)
          </label>
          <div className="grid grid-cols-3 gap-1.5">
            {[10, 15, 20].map((r) => (
              <button
                key={r}
                type="button"
                onClick={() => setRatio(r)}
                className={`touch-btn rounded-xl border text-xs font-extrabold ${
                  ratio === r ? "bg-peach border-acc text-pri" : "bg-white border-line text-ink"
                }`}
              >
                {r}%
              </button>
            ))}
          </div>
        </div>
      </section>

      {/* Peach Real-time Budget Summary Card */}
      <section className="rounded-2xl bg-peach border border-acc/30 p-4">
        <div className="flex justify-between items-baseline text-xs mb-1.5">
          <span className="text-ink/70 font-semibold">한 달 전환액 ({ratio}%)</span>
          <span className="text-sm font-extrabold text-ink">{formatWon(monthlyLimit)}</span>
        </div>
        <div className="flex justify-between items-baseline text-xs mb-3">
          <span className="text-ink/70 font-semibold">{months}개월 총 한도</span>
          <span className="text-lg font-black text-pri">{formatWon(totalLimit)}</span>
        </div>

        <div className="pt-3 border-t border-acc/25">
          <div className="flex justify-between items-baseline text-xs mb-1.5">
            <span className="font-extrabold text-ink">사용 희망 예산</span>
            <span className="font-extrabold text-trust">
              {formatWon(targetBudget)} ({targetPct}%)
            </span>
          </div>
          <input
            type="range"
            min={10}
            max={100}
            step={5}
            value={targetPct}
            onChange={(e) => setTargetPct(Number(e.target.value))}
            aria-label="사용 희망 예산 비율"
            className="w-full accent-[#BF410D] cursor-pointer"
          />
          <div className="flex justify-between text-[10px] text-muted mt-1">
            <span>최소 10%</span>
            <span>월 바우처 합계 {formatWon(monthlyVoucherTotal)}</span>
            <span>한도 100%</span>
          </div>
        </div>
      </section>
    </MobileShell>
  );
};
